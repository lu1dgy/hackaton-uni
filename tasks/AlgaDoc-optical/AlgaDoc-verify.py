"""AlgaDoc independent regression checks. Optionally export only newly acquired atlas maps."""
import argparse
import collections
import datetime as dt
import gzip
import importlib
import json
import sys

sys.dont_write_bytecode = True
import numpy as np
op = importlib.import_module('AlgaDoc-optical')
queue = importlib.import_module('AlgaDoc-queue')
check = op.check
KEYS = ('change_per_day', 'season_delta_median', 'sd', 'recent_fraction')
OUTPUT = op.HERE/'export'


def same(a,b,eps=1.e-8):
    return (a is None and b is None) or (a is not None and b is not None and abs(a-b) <= eps)


def reference(g, frames, row):
    """Recompute each quantity independently using masked arrays and only past observations."""
    d,x,_,_,scenes = frames[-1]
    target = op.DAY(d)
    check(row['date']==d and row['scenes']==scenes, 'source_mismatch')
    count = int(np.isfinite(x).sum())
    check(row['cells']==count and count >= 20 and d <= str(op.spatial.utc()), 'bad_current')
    weights = g['weights']
    check(same(row['coverage'],weights[np.isfinite(x)].sum(),5.1e-8),'bad_coverage')
    check(same(row['sd'], np.std(x[np.isfinite(x)]), 5.01e-6), 'sd')
    check(same(row['ndci_median'], np.median(x[np.isfinite(x)]), 5.01e-7), 'median')
    recent = [f for f in reversed(frames[:-1]) if 0 < (target-op.DAY(f[0])).days <= 45]
    check(row['recent_dates'] == [a[0] for a in recent], 'recent_lineage')
    expected, old = {}, []
    for year in range(target.year-1,target.year-4,-1):
        try:
            anchor = target.replace(year=year)
        except ValueError:
            anchor = target.replace(year=year,day=28)
        subset = [f for f in frames[:-1] if abs((op.DAY(f[0])-anchor).days)<=30]
        if not subset:
            continue
        expected[str(anchor)]=[f[0] for f in subset]
        old.append(np.ma.median(np.ma.masked_invalid(np.stack([f[1] for f in subset])),axis=0).filled(np.nan))
    check(row['season_dates']==expected, 'annual_lineage')
    check(all(e<d for e in sum(expected.values(),[])), 'future_season')
    for name, key, data, k, precision in [
        ('change',KEYS[0],[f[1] for f in recent[:1]],1,6),
        ('recent',KEYS[3],[f[1] for f in recent],2,5),
        ('season',KEYS[1],old,2,5)]:
        valid = np.zeros(len(x),bool)
        if len(data)>=k:
            arr = np.ma.masked_invalid(np.stack(data))
            valid = np.isfinite(x) & (arr.count(axis=0)>=k)
        share = weights[valid].sum()
        check(row['support'][name][0] == valid.sum() and same(row['support'][name][1], share, 5.1e-8), 'support')
        if share < .10 or valid.sum() < 20:
            check(row[key] is None and name in row['gaps'], 'unsupported_'+name)
            continue
        delta = x[valid]-np.ma.median(arr[:,valid],axis=0).data
        if name=='change':
            lag = (target-op.DAY(recent[0][0])).days
            check(row['change_days']==lag, 'lag')
            value = np.median(delta)/lag
        elif name=='recent':
            value = weights[valid][delta>=.05].sum()/share
        else:
            value = np.median(delta)
        check(name not in row['gaps'] and same(row[key],value,.501*10**(-precision)),key+' '+d)


def atlas(g, desc, frames, cutoff, retrieved):
    latest = desc['days'][-1]
    by = {f[0]:f for f in frames}
    recent = [by[d] for d in latest['recent_dates']]
    past = [by[d] for d in sorted(sum(latest['season_dates'].values(),[]),reverse=True)]
    output = op.spatial.reduce_frames(g, [frames[-1]]+recent, [], past)
    check(output['grid']==desc['grid'] and output['area_km2']==desc['area_km2'], 'atlas_geometry')
    check(output['optical'][0]['date']==latest['date'], 'atlas_date')
    vals = (output.get('change_per_day'), output.get('season',{}).get('delta_median'),
            output['optical'][0]['sd'], output.get('recent',{}).get('fraction'))
    for key, v in zip(KEYS,vals):
        # Some atlas versions return early with only one recent frame.
        if key == KEYS[1] and not recent and not output.get('season'):
            continue
        check(same(latest[key],v), 'atlas_'+key+'_'+str(desc['hydrolakes']))
    if 'recent' in output:
        mp = output['recent']['map']
        check(set(mp) <= set('0123') and len(mp) == g['mask'].size,'map_size')
        codes = np.frombuffer(mp.encode(),dtype='u1').reshape(g['mask'].shape)-48
        check(np.array_equal(codes>0,g['mask']), 'map_mask')
        cells = codes[g['mask']]
        check((cells>=2).sum() == latest['support']['recent'][0], 'map_common')
        frac = g['weights'][cells==3].sum()/g['weights'][cells>=2].sum()
        check(same(frac,latest[KEYS[-1]],5.01e-6),'map_share')
    output.update(retrieved=retrieved, purpose='regional check', as_of=cutoff,
                  hydrolakes=desc['hydrolakes'], grid_sha256=desc['grid_sha256'],
                  reflectance_m=desc['reflectance_m'], season_dates=latest['season_dates'],
                  comparisons_created=latest.get('comparisons_created'),
                  support=latest['support'],gaps=latest['gaps'])
    return output


def verify(obj, export=False):
    files=op.pinned(obj)
    ids, pairs, dates, countries = set(),set(),set(),set()
    totals, missed = collections.Counter(), collections.Counter()
    proposed, overlap = {}, []
    hashes = {}
    cutoff=op.DAY(obj['as_of'])
    for desc in obj['lakes']:
        i=desc['hydrolakes']
        errors=[]
        g, recalculated, frames=op.inputs(i,files[i],cutoff,errors,hashes)
        check(recalculated==desc, 'reproduction_'+str(i))
        if not frames:
            continue
        ids.add(i)
        countries.add(desc['country'])
        created={}
        for j,r in enumerate(desc['days']):
            d=r['date']
            check((i,d) not in pairs and d<=obj['as_of'],'duplicate_or_future')
            pairs.add((i,d))
            dates.add(d)
            reference(g,frames[:j+1],r)
            created[d]=r['catalog_created']
            if r['catalog_created']:
                deps=[d]+r['recent_dates']+sum(r['season_dates'].values(),[])
                check(r['comparisons_created']==max(created[a] for a in deps),'publication_dependency')
                check(r['comparisons_created'][:10]<=obj['as_of'],'future_publication')
            for k in KEYS:
                totals[k]+=int(r[k] is not None)
            for cause in r['gaps'].values():
                missed[cause]+=1
            if all(r[k] is not None for k in KEYS):
                overlap.append((i,d))
        retrieved=dt.datetime.fromtimestamp(max(p.stat().st_mtime for p in files[i]),dt.timezone.utc).date().isoformat()
        out=atlas(g,desc,frames,obj['as_of'],retrieved)
        if desc['grid_validation'] == 'recorded' and i not in queue.RESERVED and len(out['optical'])>=2:
            check(not errors, 'invalid_local_source')
            proposed[i]=out
    stats=obj['stats']
    check(len(ids)==stats['lakes'] and len(pairs)==stats['lake_days'] and len(dates)==stats['dates'], 'stats')
    check(dict(totals)==stats['metrics'],'counts')
    check(all(obj['inputs_sha256'].get(k)==v for k,v in hashes.items()),'hashes')
    for i,out in proposed.items():
        p=OUTPUT/f'AlgaDoc-spatial-{i}.json'
        if export:
            op.save(p,out)
        check(json.loads(p.read_bytes())==out, 'atlas_file_'+str(i))
    print(json.dumps(dict(stats=stats,countries=sorted(countries),all_four=len(overlap),
                          all_four_lakes=len(set(i for i,d in overlap)),gaps=missed,exports=sorted(proposed)),
                     ensure_ascii=False))


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--export',action='store_true')
    args=parser.parse_args()
    verify(json.loads(gzip.decompress(op.DEST.read_bytes())),args.export)
