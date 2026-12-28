"""Verify units, original files, exact geometries and dates before publishing station records."""
from .archive import CACHE,DATA
from .forecast import read
from .field import save
from .spatial import utc
from collections import defaultdict,Counter
from functools import lru_cache
from pathlib import Path
import math,io,csv,json,datetime as dt,gzip,hashlib,zipfile,shapely

SOURCE=DATA.parents[2]/'tasks'/'AlgaDoc-field'/'AlgaDoc-v3'
RAW=CACHE.parent/'parallel'/'AlgaDoc-field'
METRICS={'temperature':('°C',),'chlorophyll':('µg/L','mg/m³'),'secchi':('m',),'turbidity':('FNU','NTU','FTU')}
def run():
    notice=(SOURCE/'AlgaDoc-MIT.txt').read_text()
    assert 'EPFL / LéXPLORE' in notice and 'MIT License' in notice and 'THE SOFTWARE IS PROVIDED' in notice
    manifest=json.loads((SOURCE/'AlgaDoc-audit.json').read_text())
    raw=(SOURCE/'AlgaDoc-field.csv.gz').read_bytes()
    assert hashlib.sha256(raw).hexdigest()==manifest['sha256']['field.csv.gz']
    sources={item['key']:item for item in manifest['inputs']}
    @lru_cache(100)
    def verify(key):
        assert Path(key).name==key
        p=RAW/('AlgaDoc-'+key)
        with p.open('rb')as f:assert hashlib.file_digest(f,'sha256').hexdigest()==sources[key]['sha256']
        return p
    official={}
    @lru_cache(64)
    def shape(key):
        blob=json.loads(verify(key).read_bytes())
        assert not blob.get('exceededTransferLimit') and blob['spatialReference']['wkid']==4326
        items={}
        for f in blob['features']:
            rings=[shapely.Polygon(r) for r in f['geometry']['rings']]
            for g in rings:shapely.prepare(g)
            h=str(f['attributes']['Hylak_id'])
            official[h]=(f['attributes'].get('Lake_name')or'').strip()
            items[h]=rings
        return items
    @lru_cache(20000)
    def within(key,x,y):
        p=shapely.Point(x,y)
        matches=[i for i,rings in shape(key).items() if sum(g.contains(p)for g in rings)%2]
        return matches[0] if len(matches)==1 else None
    ids=set();items=defaultdict(list);index={};skips=Counter();days=set();fields=set()
    lines=csv.DictReader(io.StringIO(gzip.decompress(raw).decode('utf-8-sig')))
    now=dt.datetime.now(dt.timezone.utc)
    for r in lines:
        i=r['hylak_id'];d=r['date'];m=r['metric'];u=r['unit']
        assert i.isdigit() and r['spatial_status']=='within' and r['id']not in ids
        ids.add(r['id'])
        epfl=(r['license']=='MIT' and r['source'].startswith('EPFL LéXPLORE') and
              r['source_url'] in {'https://api.datalakes-eawag.ch/datasets/'+code for code in ('809','851')})
        if not epfl and r['license'] not in ('CC BY 4.0','CC0 1.0','CC BY 3.0','CC BY 3.0 AU (portal); CC BY 4.0 (description)'):skips['license_review']+=1;continue
        if u not in METRICS.get(m,[]):skips['unit_review']+=1;continue
        verify(r['source_file'])
        assert '2023-01-01'<=d<=str(utc()) and dt.date.fromisoformat(d)
        assert dt.datetime.fromisoformat(r['observed_by_utc'])<=now
        v=float(r['value'])
        assert math.isfinite(v) and (v>=0 if m!='temperature'else -3<=v<=50)
        if within(r['geometry_file'],float(r['lon']),float(r['lat']))!=i:skips['geometry']+=1;continue
        identity=tuple(r[k]for k in ('hylak_id','station','date','time_local','depth_top_m','depth_bottom_m','sampling','metric','value','unit','method'))
        if identity in fields:skips['repeat']+=1;continue
        fields.add(identity);days.add((i,d))
        items[i].append(r)
    primary=len(fields)
    primary_lakes=len(items)
    primary_days=len(days)
    with zipfile.ZipFile(DATA/'AlgaDoc-monitoring.zip') as z:
        for i in z.namelist():
            bundle=json.loads(z.read(i))
            official[i]=official.get(i) or (bundle['name'] or '').strip()
            for r in bundle['records']:
                assert r['hylak_id']==i and r['id'] not in ids and r['unit'] in METRICS[r['metric']]
                ids.add(r['id'])
                assert '2023-01-01'<=r['date']<=str(utc())
                identity=tuple(r[k] for k in ('hylak_id','station','date','time_local','depth_top_m','depth_bottom_m','sampling','metric','value','unit','method'))
                if identity in fields:skips['repeat']+=1;continue
                fields.add(identity)
                items[i].append(r)
                days.add((i,r['date']))
    for i,a in items.items():
        a.sort(key=lambda r:r['date'])
        r=a[0]
        name=official.get(i) or r['site'].strip() or 'Lake '+i
        entry=dict(name=name,country=r['country'],name_source='HydroLAKES' if official.get(i) else 'sample location',
                   x=float(r['lon']),y=float(r['lat']),metrics={})
        for m in sorted({v['metric']for v in a}):
            records=[v for v in a if v['metric']==m]
            entry['metrics'][m]=dict(n=len(records),start=records[0]['date'],end=records[-1]['date'],last=records[-1])
        if any(r['license']=='MIT' for r in a):
            entry['license_notice']=notice
            next(r for r in a if r['license']=='MIT')['license_notice']=notice
        entry['sources']=sorted({(r['source'],r['source_url'],r['license'])for r in a})
        restricted=sum(r.get('station_kind')=='station_center_only' for r in a)
        if restricted:
            entry.update(station_centres=restricted,only_station_centres=restricted==len(a),
                         location_note='Station centre only for these samples. The exact sampling location is unknown. Not used for pixel calibration.')
        index[i]=entry
    assert len(ids)==manifest['linked']['rows'] + read('monitoring')['field']['rows']
    with zipfile.ZipFile(DATA/'AlgaDoc-field-samples.zip','w',compression=zipfile.ZIP_DEFLATED)as z:
        for i,rows in items.items():z.writestr(i,json.dumps(rows,ensure_ascii=False,separators=(',',':')))
    save('field-index',index)
    other=set(index)-set(read('lakes'))-set(read('GLCD-archive'))-set(read('optical-sites'))
    audit=dict(core_samples=primary,core_lakes=primary_lakes,core_lake_days=primary_days,
         input_sha256=hashlib.sha256(raw).hexdigest(),additional_samples=len(fields)-primary,
         accepted=len(fields),lakes=len(items),lake_days=len(days),new_ids=len(other),skipped=skips,
         first=min(d for i,d in days),last=max(d for i,d in days),sources=sorted({(r['source'],r['source_url'],r['license'])for a in items.values()for r in a}))
    audit['station_centres']=sum(v.get('station_centres',0) for v in index.values())
    audit['lakes_only_station_centres']=sum(v.get('only_station_centres',False) for v in index.values())
    print(audit)
    (DATA/'AlgaDoc-station-import.json').write_text(json.dumps(audit,ensure_ascii=False,indent=1))
if __name__=='__main__':run()
