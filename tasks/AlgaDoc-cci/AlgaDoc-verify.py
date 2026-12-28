"""Offline, standard-library AlgaDoc checks. Use --cache for raw byte fingerprints."""
import argparse,csv,json,hashlib,statistics,datetime as dt
from pathlib import Path
HERE=Path(__file__).resolve().parent
CACHE=Path.home()/'.cache/algadoc/parallel/AlgaDoc-cci'
if not __debug__:
    raise RuntimeError('Checks require assertions enabled.')

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def load_csv(name):
    with (HERE/f'AlgaDoc-{name}.csv').open(encoding='utf-8') as f:
        return list(csv.DictReader(f))

def ranges(d,s,legacy,cache):
    compact=d.replace('-','')
    version='2.1.0' if legacy else '3.0.0'
    path='https://data.cci.ceda.ac.uk/thredds/fileServer/esacci/lakes/data/lake_products/L3S/'
    path+=f'v{version[:-2]}/merged_product/{d[:4]}/{d[5:7]}/ESACCI-LAKES-L3S-LK_PRODUCTS-MERGED-{compact}-fv{version}.nc'
    assert s['url']==path
    assert dt.date.fromisoformat(s['created'][:10])>=dt.date.fromisoformat(d)
    folder=CACHE/(('v2-' if legacy else '')+compact)
    blocks={int(p.stem):p.read_bytes() for p in folder.glob('*.bin')} if cache else {}
    for off,n,sha in s['blocks']:
        assert 0<=off<off+n<=s['total_bytes'] and len(sha)==64
        if cache:
            assert any(o<=off and off+n<=o+len(b) and
                hashlib.sha256(b[off-o:off-o+n]).hexdigest()==sha for o,b in blocks.items()),(d,off)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache',action='store_true')
    args=parser.parse_args()
    meta=json.loads((HERE/'AlgaDoc-audit.json').read_text())
    assert meta['predictive_use'] is meta['training_use'] is False
    for name,sha in meta['outputs_sha256'].items():
        assert digest(HERE/name)==sha
    for name,sha in meta['inputs_sha256'].items():
        if name.endswith('.py'):
            assert digest(HERE/name)==sha
    if args.cache:
        assert digest(CACHE/'mask.nc')==meta['mask_sha256']
    for d,s in meta['sources'].items():
        ranges(d,s,False,args.cache)
    geo=load_csv('geography')
    good={r['hydro_id']:r for r in geo if not r['reason']}
    assert len(good)==meta['grid_accepted']==len({r['cci_id'] for r in good.values()})
    assert len(geo)-len(good)==meta['grid_rejected']
    for g in good.values():
        assert int(g['n_inside'])>=10 and float(g['overlap'])>=.90 and float(g['dominance'])>=.95
        assert float(g['min_lat'])<=float(g['max_lat']) and float(g['min_lon'])<=float(g['max_lon'])
    obs=load_csv('observations')
    expected={(h,d) for h in good for d in meta['sources']}
    assert len(obs)==len(expected)
    index={(r['hydro_id'],r['date']):r for r in obs}
    assert set(index)==expected
    for (h,d),r in index.items():
        g=good[h]
        assert (r['cci_id'],r['n_inside'])==(g['cci_id'],g['n_inside'])
        n=int(r['n_keep'])
        total=int(r['n_inside'])
        assert total>=int(r['n_chla'])>=int(r['n_unc'])>=int(r['n_flags_layer_allocated_on_measured'])>=n>=0
        assert abs(100*n/total-float(r['v3_coverage_pct']))<1e-6
        assert (r['v3_status']=='accepted')==(n>=3 and n*10>=total)==bool(r['v3_mean'])
        assert (r['v2_status']=='accepted')==bool(r['v2_mean'])
        if d.startswith('2023'):
            assert r['v2_status']=='outside_v2_extract'
        if r['v3_mean']:
            assert 0<float(r['v3_mean'])<=1000 and 0<float(r['median_unc_pct'])<=200
        else:
            assert not r['median_unc_pct'] and not r['v3_median']
    for year in ('2022','2023'):
        keep=[r for r in obs if r['date'].startswith(year) and r['v3_mean']]
        assert len(keep)==meta[year]['accepted']
        assert len({r['hydro_id'] for r in keep})==meta[year]['lakes']
        assert sum(int(r['n_keep']) for r in keep)==meta[year]['kept_pixels']
    pairs=[r for r in obs if r['v2_mean'] and r['v3_mean']]
    assert len(pairs)==meta['comparison']['pairs']==sum(int(r['pairs']) for r in load_csv('comparison'))
    rel=[abs(float(r['v3_mean'])/float(r['v2_mean'])-1) for r in pairs if float(r['v2_mean'])>0]
    assert abs(statistics.median(rel)*100-meta['comparison']['median_absolute_relative_difference_pct'])<1e-6
    native=json.loads((HERE/'AlgaDoc-native.json').read_text())
    assert native['observations_sha256']==digest(HERE/'AlgaDoc-observations.csv')
    assert native['same_cells_sha256']==digest(HERE/'AlgaDoc-same-cells.csv')
    for d,s in native['sources'].items():
        ranges(d,s,True,args.cache)
    cells=load_csv('same-cells')
    assert len(cells)==len(good)*len(native['sources'])==len({(r['hydro_id'],r['date']) for r in cells})
    for r in cells:
        obs_row=index[r['hydro_id'],r['date']]
        assert r['date'] in native['sources'] and r['cci_id']==obs_row['cci_id']
        assert r['v2_archive']==obs_row['v2_mean'] and r['v3_mean']==obs_row['v3_mean']
        n=int(r['n_common'])
        assert n<=min(int(r['n_v2_inside']),int(r['n_v3_inside']))
        assert bool(r['v2_common'])==bool(r['v3_common'])==(n>=3 and n*10>=int(r['n_inside']))
    direct=[r for r in cells if r['v2_common'] and r['v3_common'] and r['v2_archive']]
    stats=native['same_support_confirmed_archive']
    assert len(direct)==stats['pairs']
    magnitude=statistics.median(abs(float(r['v3_common'])/float(r['v2_common'])-1) for r in direct)
    assert abs(magnitude*100-stats['median_absolute_relative_difference_pct'])<1e-6
    print('OK',len(good),'IDs,',meta['2023']['accepted'],'2023 lake-days,',len(pairs),
          'archive pairs,',len(direct),'same-cell pairs, cache check',args.cache)
if __name__=='__main__':
    main()
