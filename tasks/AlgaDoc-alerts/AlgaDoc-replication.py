"""AlgaDoc. Strict extension of the timing replay to all other eligible lake stations."""
from pathlib import Path
import sys, importlib, csv, io, gzip, json, statistics, argparse
from collections import defaultdict, Counter
import numpy as np

HERE=Path(__file__).resolve().parent
H=HERE.parent/'AlgaDoc-optical'/'AlgaDoc-hourly'
sys.path[:0]=[str(H),str(HERE)]
f=importlib.import_module('AlgaDoc-fchl-fetch')
m=importlib.import_module('AlgaDoc-intake-input')
base=importlib.import_module('AlgaDoc-intake')
pack=m.pack
x=f.x
prefix=HERE/'AlgaDoc-replication'
series_file=prefix.with_suffix('.csv.gz')
meta_file=HERE/'AlgaDoc-replication-input.json'
json_file=prefix.with_suffix('.json')


def select():
    cat=f.c.URL.replace('32321','32315')
    src=json.loads(x.get('catalogue-32315.json',cat,3000000,True))
    data=[r['properties'] for r in src['features'] if (r['properties']['end_utc'] or '')>='2023']
    ids=sorted({r['monitoring_location_id'] for r in data})
    loc=f.c.BASE+'monitoring-locations/items?id='+','.join(ids)+'&limit=500&f=json'
    docs=json.loads(x.get('relative-chl-sites.json',loc,500000,True))
    stations={r['properties']['id']:r for r in docs['features']}
    assert set(stations)==set(ids)
    keep={}; skip={}
    for p in sorted(data,key=lambda r:r['id']):
        key=p['id']
        site=p['monitoring_location_id']
        place=stations[site]
        if place['properties']['site_type_code']!='LK':continue
        assert p['statistic_id']=='00011' and p['unit_of_measure']=='RFU' and p['parameter_code']=='32315'
        years=[y for y in sorted(f.c.DATES) if int(p['begin_utc'][:4])<=y<=int(p['end_utc'][:4])]
        if site[5:] in f.NUMBERS:
            skip[key]=[site,'original study']
        elif len(years)<2:
            skip[key]=[site,'less than two calendar years in interval']
        else:
            keep[key]=(p,place,years)
    return keep,skip


def download():
    plan,_=select()
    for key,(p,place,years) in plan.items():
        for y in years:
            _,url=f.c.request(p['monitoring_location_id'][5:],p,y)
            try:
                for name,d in f.pages(f'fchl-{key}-{y}.json.gz',url,False):
                    print(name,len(d['features']),flush=True)
            except Exception as e:
                print('Unavailable',key,y,type(e).__name__,str(e)[:90],flush=True)
                if '429' in str(e) or 'transfer_limit' in str(e):return


def assemble():
    plan,skip=select()
    index=x.read(x.LEDGER)['files']
    sites={}; inputs={}
    for label in ['catalogue-32315.json','relative-chl-sites.json']:
        inputs[label]={k:index[label][k] for k in ('url','sha256')}
    out=io.StringIO(newline='')
    writer=csv.writer(out,lineterminator='\n')
    writer.writerow(['series','utc','rfu','modified_utc'])
    total=0
    for k,(p,loc,years) in plan.items():
        site=p['monitoring_location_id']
        station=loc['properties']
        node=dict(name=station['monitoring_location_name'],station=site,placement=p['sublocation_identifier'],
            timezone=m.ZONES[station['time_zone_abbreviation']],url='https://waterdata.usgs.gov/monitoring-location/'+site+'/')
        rows=[]; seen=set()
        try:
            for y in years:
                _,url=f.c.request(site[5:],p,y)
                for name,d in f.pages(f'fchl-{k}-{y}.json.gz',url,True):
                    qa=Counter()
                    inputs[name]=dict(sha256=index[name]['sha256'],url=index[name]['url'],screen=qa)
                    for row in d['features']:
                        r=row['properties']
                        assert r['time_series_id']==k and r['monitoring_location_id']==site and row['geometry']==loc['geometry']
                        assert r['statistic_id']=='00011' and r['parameter_code']=='32315' and r['unit_of_measure']=='RFU'
                        instant=pack.utc(r['time'])
                        assert instant.year==y and instant not in seen
                        seen.add(instant)
                        reason=pack.reject(r,m.CUTOFF)
                        if reason:
                            qa[reason]+=1
                            continue
                        if instant.minute or instant.second or instant.microsecond:
                            qa['off_hour']+=1
                            continue
                        mod=pack.utc(r['last_modified'])
                        assert instant<=mod<=m.CUTOFF
                        qa['kept']+=1
                        rows.append([k,pack.z(instant),r['value'],pack.z(mod)])
        except FileNotFoundError:
            skip[k]=[site,'incomplete download']
            continue
        writer.writerows(rows)
        total+=len(rows)
        sites[k]=node
    raw=gzip.compress(out.getvalue().encode(),mtime=0)
    series_file.write_bytes(raw)
    meta=dict(parameter='32315',unit='RFU',cutoff=pack.z(m.CUTOFF),series=sites,sources=inputs,
              sha256=x.digest(raw),valid=total,excluded=skip)
    meta_file.write_text(json.dumps(meta,indent=1,sort_keys=True)+'\n')
    print('approved exact hours',total,'series',len(sites),'excluded',Counter(p[1] for p in skip.values()))


def run():
    meta=json.loads(meta_file.read_text())
    assert base.sha(series_file)==meta['sha256'] and meta['parameter']=='32315' and meta['unit']=='RFU'
    assert base.sha(HERE/'AlgaDoc-intake.py')==json.loads((HERE/'AlgaDoc-intake.json').read_text())['code_sha256']
    a={k:np.full(base.N,np.nan) for k in meta['series']}
    with gzip.open(series_file,'rt') as src:
        for row in csv.DictReader(src):
            stamp=pack.utc(row['utc'])
            pos=base.index(stamp)
            v=a[row['series']]
            assert 0<=pos<base.N and np.isnan(v[pos]) and stamp<=pack.utc(row['modified_utc'])<=m.CUTOFF
            v[pos]=float(row['rfu'])
            assert np.isfinite(v[pos]) and v[pos]>=0
    assert sum(np.isfinite(v).sum() for v in a.values())==meta['valid']
    sites={k:base.evaluate(v,meta['series'][k]) for k,v in a.items()}
    summary={}
    for lag in ('lag_1','lag_6'):
        out=summary[lag]={}
        for schedule in ('daily','four'):
            grouped=defaultdict(list)
            for v in sites.values():
                if lag not in v:continue
                result=v[lag][schedule]
                if result['pairs']:grouped[v['station']].append(result['median_minutes'])
            out[schedule]={k:statistics.median(vals) for k,vals in grouped.items()}
    result=dict(schema=1,parameter='32315',unit='RFU',input_sha256=meta['sha256'],meta_sha256=base.sha(meta_file),
        code_sha256=base.sha(Path(__file__)),protocol_sha256=base.sha(prefix.with_suffix('.md')),
        evaluator_sha256=base.sha(HERE/'AlgaDoc-intake.py'),sites=sites,station_median_minutes=summary)
    json_file.write_text(json.dumps(result,sort_keys=True,allow_nan=False,indent=1)+'\n')
    print(len(sites),Counter(r['status'] for r in sites.values()),summary)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--download',action='store_true')
    p.add_argument('--assemble',action='store_true')
    args=p.parse_args()
    if args.download:download()
    if args.assemble:assemble()
    if args.assemble or not args.download:run()
