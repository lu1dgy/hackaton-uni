"""Import point-in-polygon optical histories. Verify the daily lineage independently."""
from .spatial import DATA,CACHE,utc,grid,HYDRO,S2,reduce_frames
from .field import save
from .forecast import read
from .archive import day
from pathlib import Path
from collections import Counter
import numpy as np
import json,gzip,hashlib,math,datetime as dt,csv

KEYS=('change_per_day','season_delta_median','sd','recent_fraction')
def pack(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def digest(data):return hashlib.sha256(data).hexdigest()

def station_checks(src,checks,out):
    from .field_import import SOURCE
    path=src.parent/'AlgaDoc-optical-stations.csv.gz'
    assert digest(path.read_bytes())==checks[path.name]
    with gzip.open(SOURCE/'AlgaDoc-field.csv.gz','rt',encoding='utf-8-sig')as f:
        field={r['id']:r for r in csv.DictReader(f)}
    seen=set()
    counts=Counter()
    with gzip.open(path,'rt',encoding='utf-8-sig')as f:
        for r in csv.DictReader(f):
            i=r['hydrolakes']
            key=(r['field_id'],i,r['satellite_date_utc'])
            assert key not in seen and r['station_kind']!='station_center_only'
            seen.add(key)
            assert out[i]['grid_sha256']==r['grid_sha256']
            date=r['satellite_date_utc']
            dayrow=next(a for a in out[i]['days'] if a['date']==date)
            assert abs(dayrow['ndci_median']-float(r['lake_ndci_median']))<1e-5
            assert abs(day(r['satellite_date_local'])-day(r['field_date_local']))<=1
            if r['dataset']=='AlgaDoc-field':
                record=field[r['field_id']]
                assert record['hylak_id']==i and record['date']==r['field_date_local'] and record['metric']=='chlorophyll'
                assert record['station_kind']!='station_center_only'
            elif r['dataset']=='WQP':
                assert not r['field_chl_ug_L']
            else:raise ValueError('Unverified station source')
            counts['same_local_day']+=int(r['satellite_date_local']==r['field_date_local'])
            counts['valid_center']+=int(r['center_status']=='valid_center')
            counts['all_scenes_within_24h']+=int(r['all_scenes_within_24h']=='1')
            if r['strict_pre_sample']=='1':
                assert r['sample_time_utc'] and dt.datetime.fromisoformat(r['comparisons_created'] or r['catalog_created'])<=dt.datetime.fromisoformat(r['sample_time_utc'])
                counts['strict_pre_sample']+=1
    return dict(sha256=checks[path.name],rows=len(seen),lakes=len({i for k,i,d in seen}),
             training_used=0,reason='Sparse local matchups. Dates and spatial scales differ.',**counts)

def import_series():
    src=DATA.parents[2]/'tasks/AlgaDoc-optical/AlgaDoc-stage4/AlgaDoc-final/AlgaDoc-optical-history.json.gz'
    checks=json.loads((src.parent/'AlgaDoc-checksums.json').read_bytes())
    raw=src.read_bytes()
    assert digest(raw)==checks[src.name]
    data=json.loads(gzip.decompress(raw))
    assert data['schema']=='AlgaDoc-optical-history/1'
    assert data['polygon_source']==HYDRO and data['stac']==S2
    assert data['minimum_cells']==20 and data['threshold']==.05 and data['minimum_coverage']==.1
    assert data['season_offsets']==[1,2,3] and data['recent_days']==45 and data['season_half_window']==30
    assert data['collection']=='sentinel-2-c1-l2a' and data['as_of']<=str(utc())
    locations={'research':CACHE,'optical':CACHE.parent/'parallel/AlgaDoc-optical'}
    def fetch(source):
        prefix,rel=source.split('/',1)
        base=locations[prefix].resolve()
        p=(base/rel).resolve()
        assert p.is_relative_to(base)
        b=p.read_bytes()
        assert digest(b)==data['inputs_sha256'][source]
        return json.loads(gzip.decompress(b) if rel.endswith('.gz') else b)
    out={};used=set();stats=Counter();lines=[];other={};maps={};gaps=Counter()
    for a in data['lakes']:
        i=a['hydrolakes'];key=str(i)
        if not a.get('days'):continue
        assert 0<i<=9999999 and key not in out
        poly=fetch(a['polygon'])
        assert poly['attributes']['Hylak_id']==i
        g=grid(poly)
        geo=digest(pack([i,g['area'],poly['geometry']['rings']]))
        fingerprint=digest(pack([geo,g['mask'].shape,g['bounds']])+g['mask'].tobytes()+np.round([g['xs'],g['ys']],11).astype('<f8').tobytes())
        assert a['geometry_sha256']==geo and a['grid_sha256']==fingerprint
        if key not in read('lakes') and key not in read('more-lakes'):
            other[key]=[a.get('name'),a.get('country'),float(g['ys'].mean()),float(g['xs'].mean())]
        dates=set();stored={}
        for r in sorted(a['days'],key=lambda r:r['date']):
            t=r['date'];parsed=dt.date.fromisoformat(t)
            assert t not in dates and t<=data['as_of']
            assert r['cells']>=20 and .1<=r['coverage']<=1 and 0<=r['sd']<=1.00001
            assert r['scenes'] and all(t.replace('-','')+'T'in s for s in r['scenes'])
            assert all(d in dates and 0<day(t)-day(d)<=45 for d in r['recent_dates'])
            for anchor,earlier in r['season_dates'].items():
                assert all(d in dates and abs(day(d)-day(anchor))<=30 for d in earlier)
                assert 1<=parsed.year-int(anchor[:4])<=3
            if r['change_per_day'] is not None:assert t and 1<=r['change_days']<=45 and r['change_days']==day(t)-day(r['recent_dates'][0])
            if r['season_delta_median'] is not None:assert len(r['season_dates'])>=2
            if r['recent_fraction'] is not None:assert 0<=r['recent_fraction']<=1 and len(set(r['recent_dates']))>=2
            for k,kind in zip(KEYS,['change','season',None,'recent']):
                if r[k] is None:
                    gaps[k]+=1;continue
                assert math.isfinite(r[k])
                if kind:assert r['support'][kind][0]>=20 and .1<=r['support'][kind][1]<=1
                stats[k]+=1
            dates.add(t)
            used.add((i,t))
            lines.append([i,t,r['coverage'],r['cells'],r['ndci_median'],*[r[k]for k in KEYS],
                  *(r['support'][kk][1]for kk in ('change','season','recent')),'|'.join(r['scenes'])])
            if r['source'] not in stored:stored[r['source']]=fetch(r['source'])
        out[key]=a
        # Independently recompute the latest map from the verified older cache layout.
        dest=DATA/f'AlgaDoc-spatial-{i}.json'
        previous=json.loads(dest.read_text())if dest.exists()else {}
        z=max(a['days'],key=lambda r:r['date'])
        frames={}
        for r in a['days']:
            raw_series=stored[r['source']]
            if isinstance(raw_series,dict):
                assert raw_series['hydrolakes']==i and raw_series['grid_sha256']==fingerprint
                raw_series=[raw_series['frame']]
            if not isinstance(raw_series,list):continue
            for v in raw_series:
                if len(v)==5 and v[0]==r['date']:
                    frames[v[0]]=(v[0],np.asarray(v[1],float),np.asarray(v[2],float),v[3],v[4])
        recent=[z['date'],*z['recent_dates']]
        season=[d for prior in z['season_dates'].values() for d in prior]
        if all(d in frames for d in recent+season):
            test=reduce_frames(g,[frames[d]for d in recent],[],[frames[d]for d in season])
            for k,value in zip(KEYS,[test.get('change_per_day'),test.get('season',{}).get('delta_median'),test['optical'][0]['sd'],test.get('recent',{}).get('fraction')]):
                if z[k] is None:assert value is None
                else:assert value is not None and abs(value-z[k])<.0001,(i,k,value,z[k])
            if not previous.get('optical') or previous['optical'][0]['date']<=z['date']:
                test.update(thermal=previous.get('thermal',[]),retrieved=data['as_of'],purpose='verified optical archive')
                maps[dest]=test
    assert len(used)==data['stats']['lake_days']
    links=station_checks(src,checks,out)
    for dest,obj in maps.items():dest.write_bytes(pack(obj))
    save('optical-history',out)
    save('optical-sites',other)
    summary=dict(station_matches=links,as_of=data['as_of'],source=data['sensor'],sha256=digest(raw),days=len(lines),dates=len({t for i,t in used}),
        first=min(t for i,t in used),last=max(t for i,t in used),lakes=len(out),additional=len(other),metrics=stats,gaps=gaps)
    (DATA/'AlgaDoc-optical-audit.json').write_text(json.dumps(summary,indent=1))
    with (DATA/'AlgaDoc-optical.csv').open('w',encoding='utf-8-sig',newline='')as f:
        w=csv.writer(f)
        w.writerow(['HydroLAKES','date_UTC','coverage','cells','NDCI_median',*KEYS,'change_coverage','season_coverage','recent_coverage','scene_ids'])
        w.writerows(lines)
    print(summary)
if __name__=='__main__':import_series()
