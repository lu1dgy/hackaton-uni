"""AlgaDoc • Same-cell product comparison. Isolate the effect of spatial support in 2022."""
import argparse,sys,json,csv,runpy,datetime as dt
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
analysis=runpy.run_path(str(HERE/'AlgaDoc-compare.py'))
reader=analysis['reader']
np=analysis['np']
h5py=analysis['h5py']
decimal=analysis['decimal']
gate=analysis['gate']
OLD_DAYS=['20220122','20220410','20220725','20221006']

def source(d,fetch,coords):
    remote=reader['Remote'](d,fetch,legacy=True)
    with h5py.File(remote,'r') as f:
        assert f.attrs['time_coverage_start'].decode()==d+'T000000Z'
        assert f.attrs['time_coverage_end'].decode()==d+'T235959Z'
        assert f.attrs['product_version'].decode()=='v2.1.0'
        lat=f['lat'][:]
        lon=f['lon'][:]
        assert np.max(np.abs(lat.astype(float)-(np.arange(21600)+.5)/120+90))<1e-5
        assert np.max(np.abs(lon.astype(float)-(np.arange(43200)+.5)/120+180))<1e-5
        old=f['chla_mean']
        assert old.shape==(1,21600,43200)
        assert old.attrs['units'].decode()=='mg.m-3'
        assert old.fillvalue>1e30
        assert old.attrs['valid_min'][0]==0 and old.attrs['valid_max'][0]==1000
        assert 'scale_factor' not in old.attrs and 'add_offset' not in old.attrs
        h,w=old.chunks[1:]
        unique=len(set(zip(coords[:,0]//h,coords[:,1]//w)))
        if unique>48:
            raise RuntimeError(f'Native v2.1 would require {unique} tiles. Limit scope explicitly.')
        data=analysis['tile_data'](old,coords)
        meta=dict(created=f.attrs['date_created'].decode(),tracking_id=f.attrs['tracking_id'].decode(),
                  version=f.attrs['product_version'].decode(),units=old.attrs['units'].decode(),
                  native_chunks=list(old.chunks),lat_dtype=str(lat.dtype),lon_dtype=str(lon.dtype),
                  first_lat_step=float(lat[1]-lat[0]),first_lon_step=float(lon[1]-lon[0]))
    meta.update(url=remote.url,total_bytes=remote.total,
                blocks=[[s,len(remote.blocks[s]),val] for s,val in sorted(remote.used.items())])
    return meta,data

def same_cells(legacy,v3):
    chl,unc,q=v3
    old=np.isfinite(legacy)&(legacy>0)&(legacy<=1000)
    new=np.isfinite(chl)&(chl>0)&(chl<=1000)&np.isfinite(unc)&(unc>0)&(unc<=200)&(q==0)
    matched=old&new
    n=int(matched.sum())
    ok=gate(n,len(chl))
    return dict(n_inside=len(old),n_v2_inside=int(old.sum()),n_v3_inside=int(new.sum()),n_common=n,
        v2_inside=decimal(legacy[old].mean()) if gate(int(old.sum()),len(old)) else None,
        v2_common=decimal(legacy[matched].mean()) if ok else None,
        v3_common=decimal(chl[matched].mean()) if ok else None,
        common_cell_median_absolute_delta=decimal(np.median(np.abs(chl[matched]-legacy[matched]))) if ok else None)

def deviations(rows,a,b):
    subset=[r for r in rows if r[a] is not None and r[a]>0 and r[b] is not None]
    if not subset:
        return dict(pairs=0)
    rel=np.asarray([r[b]/r[a] for r in subset])
    diff=np.asarray([r[b]-r[a] for r in subset])
    return dict(denominator=a,comparison=b,pairs=len(subset),
                lakes=len({r['hydro_id'] for r in subset}),lower=int((rel<1).sum()),
                median_ratio=decimal(np.median(rel)),median_abs_diff=decimal(np.median(np.abs(diff))),
                median_absolute_relative_difference_pct=decimal(np.median(np.abs(rel-1))*100),
                ratio_outside_0_8_to_1_2=int((np.abs(rel-1)>.20000001).sum()))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--download',action='store_true',help='Retrieve v2.1 ranges from CEDA serially')
    args=parser.parse_args()
    fetch=reader['Fetch'](args.download)
    accepted,_=analysis['space']['crosswalk']()
    coords=np.concatenate([xy for _,xy in accepted.values()])
    if args.download:
        for d in OLD_DAYS:
            src,x=source(d,fetch,coords)
            print(d,src['native_chunks'],fetch.requests,fetch.bytes,flush=True)
        return
    sourcefile=HERE/'AlgaDoc-observations.csv'
    with sourcefile.open() as f:
        saved={(v['hydro_id'],v['date']):v for v in csv.DictReader(f)}
    rows=[]
    inputs={}
    for d in OLD_DAYS:
        date=dt.datetime.strptime(d,'%Y%m%d').date().isoformat()
        inputs[date],native=source(d,fetch,coords)
        meta,new=analysis['collect'](d,coords,False)
        j=0
        for h,(info,xy) in accepted.items():
            k=j+len(xy)
            value=same_cells(native[j:k],[v[j:k] for v in new])
            obs=saved[h,date]
            assert int(obs['n_keep'])==value['n_v3_inside']
            rows.append(dict(date=date,hydro_id=h,cci_id=info['cci_id'],name=info['name'],
                       v2_archive=float(obs['v2_mean']) if obs['v2_mean'] else None,
                       v3_mean=float(obs['v3_mean']) if obs['v3_mean'] else None,**value))
            j=k
        assert j==len(coords)
    pairs=[r for r in rows if r['v2_archive'] is not None and r['v2_common'] is not None]
    output=dict(sources=inputs,block_schema=['offset','length','sha256'],
            doi_native='https://doi.org/10.5285/7fc9df8070d34cacab8092e45ef276f1',
            ceda_publication='2024-04-04',
            variable_v2='chla_mean',variable_v3='chla',screen='positive values <=1000 both versions, v3 uncertainty and flags',
            all_same_support=deviations(rows,'v2_common','v3_common'),
            same_support_confirmed_archive=deviations(pairs,'v2_common','v3_common'),
            archive_vs_v3=deviations(pairs,'v2_archive','v3_mean'),
            archive_vs_v2_inside=deviations(pairs,'v2_archive','v2_inside'),
            archive_vs_v2_common=deviations(pairs,'v2_archive','v2_common'),
            v3_all_vs_v3_common=deviations(pairs,'v3_mean','v3_common'),
            common_pixels_confirmed_archive=sum(r['n_common'] for r in pairs),
            observations_sha256=analysis['digest'](sourcefile))
    analysis['write'](rows,'same-cells')
    output['same_cells_sha256']=analysis['digest'](HERE/'AlgaDoc-same-cells.csv')
    (HERE/'AlgaDoc-native.json').write_text(json.dumps(output,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    print({k:v for k,v in output.items() if k!='sources'})
    print([r for r in rows if r['hydro_id']=='1414'])
if __name__=='__main__':
    main()
