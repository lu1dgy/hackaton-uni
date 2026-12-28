"""AlgaDoc • Reconcile ESA Lakes_cci v3.0.0 with local HydroLAKES IDs and archived v2.1 days.

Only a same-day comparison of products. This module never updates the forecast or fits a transfer.
"""
import os,sys,runpy,csv,json,zipfile,hashlib,datetime as dt,argparse
from pathlib import Path
from collections import Counter
for var in ('VECLIB_MAXIMUM_THREADS','OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS'):
    os.environ[var]='1'
sys.dont_write_bytecode=True
import numpy as np
import shapely,h5py
HERE=Path(__file__).resolve().parent
space=runpy.run_path(str(HERE/'AlgaDoc-space.py'))
from modules.outlook.features import START,MIN_REF
reader=space['reader']
OLD=space['CACHE']/'hylak_id.zip'
archive=space['archive']
load=space['load']
iso=space['iso']
DATES=reader['SAMPLE']

def decimal(x):
    return round(float(x),6)

def digest(p):
    with open(p,'rb') as f:
        h=hashlib.sha256()
        for b in iter(lambda:f.read(1<<20),b''):
            h.update(b)
    return h.hexdigest()

def sanity_check_days():
    # The preselected dates optimise old data availability, never the new concentration.
    selection='1414 1261 1282 1301 1361 1698 792 829 1479 1430 78 16 9 1591'.split()
    quality=Counter()
    for j,h in enumerate(selection):
        for t in load(archive(),h)[:,0]:
            date=iso(t)
            if date.startswith('2022-'):
                quality[date.replace('-','')]+=3 if j<4 else 1
    result=[]
    for m in range(1,13):
        potential=['2022%02d%02d'%(m,d) for d in range(1,29)]
        result.append(max(potential,key=lambda s:(quality[s],-abs(int(s[6:])-15),s)))
    assert result==reader['D22'], result

def old_values(accepted,dates):
    """Cross-check the actual AlgaDoc archive, without inferring a sole reason for absent rows."""
    result={}
    with zipfile.ZipFile(OLD) as z:
        for h in accepted:
            data=load(archive(),h)
            use={iso(v[0]):v for v in data if iso(v[0]) in dates}
            ref=data[data[:,0]<START]
            p80=None
            if len(ref)>=MIN_REF and np.ptp(ref[:,0])>=730:
                m,t=np.percentile(ref[:,1],[50,80])
                if t>0 and m<t:
                    p80=decimal(t)
            rows=z.read(h+'.csv').decode().splitlines()
            assert rows[0].split(',')[3:7]==['chla_mean_mean','chla_mean_sd','chla_mean_count','chla_mean_coverage_ratio']
            raw={line[:10]:[float(v) for v in line.split(',')[1:]] for line in rows[1:] if line[:10] in dates}
            for d in dates:
                state='outside_v2_extract' if d[:4]>'2022' else 'absent_v2_extract'
                r=raw.get(d)
                if r is not None:
                    assert d[:4]<='2022'
                    state='rejected_v2_qa'
                    ok=(np.all(np.isfinite(r)) and min(r[4::7])>=3 and min(r[5::7])>=10)
                    assert ok==(d in use)
                if d in use:
                    assert r is not None
                    assert np.allclose([use[d][k] for k in (1,4,7)],[r[2],r[3],r[5]],atol=1e-5)
                    state='accepted'
                result[h,d]=dict(v2_status=state,v2_mean=r[2] if state=='accepted' else None,
                    v2_count=int(r[4]) if r else None,v2_coverage_pct=r[5] if r else None,
                    v2_daily_p80=p80)
    return result

def core_mask(coords):
    # 3x3 erosion of only the cells of the same lake inside the same outline.
    linear=coords[:,0]*43200+coords[:,1]
    return np.logical_and.reduce([np.isin(linear+dy*43200+dx,linear)
        for dy in (-1,0,1) for dx in (-1,0,1) if (dy or dx)])

def tile_data(a,coords):
    h,w=a.chunks[1:]
    y,x=coords.T
    output=np.full(len(coords),np.nan)
    stride=1+(a.shape[2]-1)//w
    tile_ids=(y//h)*stride+x//w
    for tile in np.unique(tile_ids):
        yy=(tile//stride)*h
        xx=(tile%stride)*w
        if a.id.get_chunk_info_by_coord((0,int(yy),int(xx))).byte_offset is None:
            continue
        select=tile_ids==tile
        block=a[0,yy:yy+h,xx:xx+w]
        output[select]=block[y[select]-yy,x[select]-xx]
    return output

def gate(n,total):
    return n>=3 and 10*n>=total

def aggregate(chl,unc,q,inner):
    present=np.isfinite(chl)&(chl>0)&(chl<=1000)
    measured=present&np.isfinite(unc)&(unc>0)&(unc<=200)
    has_bits=measured&np.isfinite(q)
    keep=has_bits&(q==0)
    n=int(keep.sum())
    enough=gate(n,len(chl))
    pre_ok=gate(int(present.sum()),len(chl))
    centre=keep&inner
    centre_ok=gate(int(centre.sum()),int(inner.sum()))
    reason=('accepted' if enough else 'no_valid_chla' if not present.any() else
            'none_after_screen' if not n else 'fewer_than_3' if n<3 else 'coverage_under_10pct')
    bits=int(np.bitwise_or.reduce(q[has_bits].astype('uint16'),initial=0))
    cyanobacteria=(np.nan_to_num(q).astype('uint16')&512)!=0
    macrophytes=(np.nan_to_num(q).astype('uint16')&1024)!=0
    return dict(v3_status=reason,n_inside=len(chl),n_chla=int(present.sum()),n_unc=int(measured.sum()),
                n_flags_layer_allocated_on_measured=int(has_bits.sum()),flags_or_on_measured=bits,
                n_cyano_flag=int(cyanobacteria.sum()),n_cyano_with_chla=int((cyanobacteria&present).sum()),
                n_macrophyte_or_mix_flag=int(macrophytes.sum()),n_keep=n,
                v3_coverage_pct=decimal(100*n/len(chl)),
                v3_mean=decimal(chl[keep].mean()) if enough else None,
                v3_sd=decimal(chl[keep].std(ddof=0)) if enough else None,
                v3_median=decimal(np.median(chl[keep])) if enough else None,
                v3_p10=decimal(np.percentile(chl[keep],10)) if enough else None,
                v3_p90=decimal(np.percentile(chl[keep],90)) if enough else None,
                median_unc_pct=decimal(np.median(unc[keep])) if enough else None,
                diagnostic_pre_mean=decimal(chl[present].mean()) if pre_ok else None,
                n_core=int(inner.sum()),n_core_keep=int(centre.sum()),
                diagnostic_core_mean=decimal(chl[centre].mean()) if centre_ok else None)

def collect(d,coords,preview):
    remote=reader['Remote'](d,reader['Fetch'](False))
    with h5py.File(remote,'r')as f:
        reader['validate'](f,d)
        source={} if preview else reader['verify_source'](f,d,remote)
        ds,du,dq=(f[reader[key]] for key in ('CHL','UNC','FLAGS'))
        for layer,maxval in [(ds,1000),(du,200)]:
            assert layer.attrs['valid_min'][0]==0 and layer.attrs['valid_max'][0]==maxval
            assert layer.fillvalue>1e30
        assert dq.fillvalue==0
        raw=[tile_data(v,coords) for v in [ds,du,dq]]
    source.update(url=remote.url,total_bytes=remote.total,
                  blocks=[[s,len(remote.blocks[s]),val] for s,val in sorted(remote.used.items())])
    return source,raw

def summarize(rows,field='v3_mean'):
    pairs=[r for r in rows if r[field] is not None and r['v2_mean'] is not None]
    ratio=[r[field]/r['v2_mean'] for r in pairs if r['v2_mean']>0]
    diff=[r[field]-r['v2_mean'] for r in pairs]
    # Daily diagnostic only. No inference about the forecast's seven-day median.
    eligible=[r for r in pairs if r['v2_daily_p80'] is not None]
    changed=[r for r in eligible if (r[field]>r['v2_daily_p80'])!=(r['v2_mean']>r['v2_daily_p80'])]
    def median(a):
        return decimal(np.median(a)) if len(a) else None
    return dict(pairs=len(pairs),paired_lakes=len({r['hydro_id'] for r in pairs}),
        positive_denominator=len(ratio),v3_lower=sum(x<0 for x in diff),median_diff=median(diff),
        median_abs_diff=median(np.abs(diff)),median_ratio=median(ratio),
        median_absolute_relative_difference_pct=median(np.abs(np.asarray(ratio)-1)*100),
        ratio_outside_0_8_to_1_2=sum(r<.8 or r>1.2 for r in ratio),
        has_daily_p80=len(eligible),opposite_daily_p80_side=len(changed),
        opposite_daily_p80_side_both_over_0_1_away=sum(
            min(abs(r[k]-r['v2_daily_p80']) for k in ['v2_mean',field])>.100001 for r in changed))

def breakdown(rows):
    usable=[r for r in rows if r['v3_status']=='accepted']
    countries=set(r['country'] for r in usable if r['country'])
    return dict(attempted=len(rows),accepted=len(usable),lakes=len({r['hydro_id'] for r in usable}),
                country_labels=len(countries),labels=sorted(countries),
                no_country_lakes=len({r['hydro_id'] for r in usable if not r['country']}),
                days=len({r['date'] for r in usable}),kept_pixels=sum(r['n_keep'] for r in usable),
                lake_days_with_cyano_bit=sum(r['n_cyano_flag']>0 for r in rows),
                cyano_cells=sum(r['n_cyano_flag'] for r in rows),
                cyano_cells_with_chla=sum(r['n_cyano_with_chla'] for r in rows),
                v3_status=dict(Counter(r['v3_status'] for r in rows)),
                v2_status=dict(Counter(r['v2_status'] for r in rows)),
                joint_status=dict(Counter(r['v2_status']+'|'+r['v3_status'] for r in rows)))

def write(rows,name):
    with (HERE/('AlgaDoc-'+name+'.csv')).open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preview',nargs='+',choices=reader['DATES'],
                        help='Local diagnostics only. No output files, skip additional metadata checks.')
    args=parser.parse_args()
    meta_source=json.loads((OLD.parent/'zenCCI').read_text())
    assert meta_source['doi']=='10.5281/zenodo.20347115'
    for p in [OLD,OLD.parent/'code.zip']:
        expected=next(item['checksum'] for item in meta_source['files'] if item['key']==p.name)
        assert 'md5:'+hashlib.md5(p.read_bytes()).hexdigest()==expected
    sanity_check_days()
    accepted,rejected=space['crosswalk']()
    dates=sorted(args.preview or DATES)
    assert len(set(dates))==len(dates)
    old=old_values(accepted,{dt.datetime.strptime(d,'%Y%m%d').date().isoformat() for d in dates})
    maskfile=reader['CACHE']/'mask.nc'
    meta=dict(product='Lakes_cci v3.0.0',archive='Zenodo 20347115, Lakes_cci v2.1 derived',
              doi_archive='https://doi.org/10.5281/zenodo.20347115',
              dataset='https://catalogue.ceda.ac.uk/uuid/a56dba09df8a42ec9fba8b8c7a5e1f69/',
              doi_product='https://doi.org/10.5285/a56dba09df8a42ec9fba8b8c7a5e1f69',
              ceda_publication='2026-03-18',zenodo_publication='2026-05-22',
              coordinates='EPSG:4326 pixel centres, 1/120 degree, ascending lat/lon',
              value='chlorophyll-a, mg m-3; uncertainty percent',
              mask_url=reader['BASE']+reader['MASK'],mask_sha256=digest(maskfile),
              mask='ESA CCI LAKE mask v2, product_version 1.0, 2021-10-06',
              flags=reader['TERMS'],flag_fill_zero_ambiguous=True,
              grid_accepted=len(accepted),grid_rejected=len(rejected),
              block_schema=['offset','length','sha256'],sources={},
              predictive_use=False,training_use=False)
    coords=np.concatenate([x for _,x in accepted.values()])
    inner=np.concatenate([core_mask(x) for _,x in accepted.values()])
    assert len(np.unique(coords[:,0]*43200+coords[:,1]))==len(coords)
    rows=[]
    for d in dates:
        date=dt.datetime.strptime(d,'%Y%m%d').date().isoformat()
        meta['sources'][date],layers=collect(d,coords,bool(args.preview))
        j=0
        for h,(info,xy) in accepted.items():
            k=j+len(xy)
            agg=aggregate(*(layer[j:k] for layer in layers),inner[j:k])
            rows.append(dict(date=date,hydro_id=h,cci_id=info['cci_id'],name=info['name'],
                    country=info['country'],**agg,**old[h,date]))
            j=k
        assert j==len(coords)
    assert len({(r['date'],r['hydro_id']) for r in rows})==len(accepted)*len(dates)
    for year in ('2022','2023'):
        meta[year]=breakdown([r for r in rows if r['date'].startswith(year)])
    by_lake=[]
    for h,(info,xy) in accepted.items():
        subset=[r for r in rows if r['hydro_id']==h]
        ratios=[r['v3_mean']/r['v2_mean'] for r in subset if r['v3_mean'] is not None
                and r['v2_mean'] is not None and r['v2_mean']>0]
        by_lake.append(dict(hydro_id=h,cci_id=info['cci_id'],name=info['name'],country=info['country'],
            accepted_2023=sum(r['date'].startswith('2023') and r['v3_mean'] is not None for r in subset),
            below_0_8=sum(x<.8 for x in ratios),above_1_2=sum(x>1.2 for x in ratios),
            **summarize(subset)))
    pairs=[r for r in rows if r['v3_mean'] is not None and r['v2_mean'] is not None]
    matched=[r for r in pairs if min(r['v3_coverage_pct'],r['v2_coverage_pct'])>=50
             and abs(r['n_keep']/r['v2_count']-1)<=.1]
    core=[r for r in pairs if r['diagnostic_core_mean'] is not None]
    meta['pair_counts_per_lake']=dict(sorted(Counter(r['pairs'] for r in by_lake).items()))
    meta['pairs_per_2023_lake']=dict(sorted(Counter(r['pairs'] for r in by_lake if r['accepted_2023']).items()))
    meta['accepted_dates_per_2023_lake']=dict(sorted(Counter(r['accepted_2023'] for r in by_lake).items()))
    multi=[r for r in by_lake if r['positive_denominator']>=4]
    if multi:
        meta['four_or_more_pairs']=dict(lakes=len(multi),
            opposite_gt20pct_both_directions=sum(bool(r['below_0_8'] and r['above_1_2']) for r in multi),
            median_of_lake_median_ratios=decimal(np.median([r['median_ratio'] for r in multi])),
            median_of_lake_median_absolute_relative_difference_pct=decimal(
                np.median([r['median_absolute_relative_difference_pct'] for r in multi])))
    meta['comparison']=summarize(rows)
    meta['old_ge_1mg_m3']=summarize([r for r in pairs if r['v2_mean']>=1])
    meta['coverage_ge50_counts_within_10pct']=summarize(matched)
    meta['pre_screen_same_pairs']=summarize(pairs,'diagnostic_pre_mean')
    meta['core_same_pairs']=summarize(core)
    meta['core_erosion']=summarize(core,'diagnostic_core_mean')
    meta['per_date']={d:dict(accepted=sum(r['date']==d and r['v3_mean'] is not None for r in rows),
                  **summarize([r for r in rows if r['date']==d])) for d in sorted(meta['sources'])}
    for k in ['2022','2023','comparison','pair_counts_per_lake','coverage_ge50_counts_within_10pct',
              'core_erosion','pre_screen_same_pairs']:
        print(k,meta[k])
    print('Kinneret',[(r['date'],r['v2_mean'],r['v3_mean'],r['n_keep']) for r in rows if r['hydro_id']=='1414'])
    if args.preview:
        return
    meta['inputs_sha256']={p.name:digest(p) for p in [Path(archive().filename),OLD,
        OLD.parent/'zenCCI',OLD.parent/'code.zip',
        space['DATA']/'AlgaDoc-lakes.json',space['DATA']/'AlgaDoc-names.json',
        *sorted((space['CACHE']/'shore').glob('*.gz')),*sorted(HERE.glob('*.py'))]}
    meta['versions']=dict(numpy=np.__version__,shapely=shapely.__version__,h5py=h5py.__version__)
    write(sorted([d for d,x in accepted.values()]+rejected,key=lambda r:int(r['hydro_id'])),'geography')
    write(rows,'observations')
    write(by_lake,'comparison')
    meta['outputs_sha256']={p.name:digest(p) for p in [HERE/('AlgaDoc-'+s+'.csv')
                                            for s in ('geography','observations','comparison')]}
    (HERE/'AlgaDoc-audit.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2,allow_nan=False)+'\n')

if __name__=='__main__':
    main()
