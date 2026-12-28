"""AlgaDoc field campaign. Read-only source audit and explicit station/scene joins."""
import collections
import csv
import datetime as dt
import gzip
import importlib
import io
import json
import math
from pathlib import Path
import sys
import zipfile
from zoneinfo import ZoneInfo

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
q=importlib.import_module('AlgaDoc-queue')
op,t=q.op,q.transport
import numpy as np
import shapely

WORK=op.CACHE/'AlgaDoc-stage2'
FIELD=op.ROOT/'tasks/AlgaDoc-field'
RAW=op.CACHE.parent/'AlgaDoc-field'
DATA=q.DATA
check,save,DAY=op.check,op.save,op.DAY
ZONES={'China':'Asia/Shanghai','Australia':'Australia/Sydney','Italy':'Europe/Rome',
       'Finland':'Europe/Helsinki','Switzerland':'Europe/Zurich'}
OFFSETS={'EDT':-4,'EST':-5,'CDT':-5,'CST':-6,'MDT':-6,'MST':-7,'PDT':-7,'PST':-8}
ALLOWED={'CC BY 4.0','CC0 1.0','CC BY 3.0','CC BY 3.0 AU (portal); CC BY 4.0 (description)'}
UTC=dt.timezone.utc


def now():
    return dt.datetime.now(UTC).replace(microsecond=0)


def csv_bytes(rows,columns):
    buf=io.StringIO()
    w=csv.DictWriter(buf,columns,lineterminator='\n',extrasaction='ignore')
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode('utf-8')


def table(path,rows,columns):
    b=csv_bytes(rows,columns)
    op.atomic(path,gzip.compress(b,mtime=0) if path.suffix=='.gz' else b)


def local_zone(r):
    s=r['tz']
    if s in OFFSETS:
        return dt.timezone(dt.timedelta(hours=OFFSETS[s]))
    if s in ZONES.values():
        return ZoneInfo(s)
    return None


def valid_time(r):
    if not r['time_local']:
        return None
    try:
        local=dt.datetime.fromisoformat(r['date']+'T'+r['time_local'])
        if local.utcoffset() is None:
            zone=local_zone(r)
            if zone is None:
                return None
            local=local.replace(tzinfo=zone)
        return local.astimezone(UTC)
    except ValueError:
        return None


def stamps(rows,stamp):
    return {r['id'] for r in rows if r.get('observed_by_utc') and
            dt.datetime.fromisoformat(r['observed_by_utc'])>stamp}


def contains(feature,xy):
    xx,yy=np.asarray(xy,dtype=float).T
    inside=np.zeros(len(xx),bool)
    for ring in feature['geometry']['rings']:
        p=shapely.Polygon(ring)
        check(len(ring)>=4 and ring[0]==ring[-1], 'open_ring')
        if not p.is_valid:
            z=shapely.make_valid(p)
            check(z.is_valid and z.geom_type in ('Polygon','MultiPolygon') and
                  p.boundary.equals(z.boundary) and math.isclose(z.area,p.area,rel_tol=1.e-10,abs_tol=1.e-15),
                  'invalid_station_ring')
            p=z
        shapely.prepare(p)
        inside ^= shapely.contains_xy(p,xx,yy)
    return inside


def lake_path(i):
    return WORK/'polygons'/f'AlgaDoc-{i}.json'


def field_rows(stamp,audit):
    manifest=json.loads((FIELD/'AlgaDoc-audit.json').read_bytes())
    content=(FIELD/'AlgaDoc-field.csv.gz').read_bytes()
    digest=op.digest(content)
    check(digest==manifest['sha256']['field.csv.gz'],'changing_field_archive')
    audit['field_sha256']=digest
    checks={v['key']:v['sha256'] for v in manifest['inputs']}
    def source(key):
        check(Path(key).name==key,'source_key')
        b=(RAW/('AlgaDoc-'+key)).read_bytes()
        check(op.digest(b)==checks[key],'field_input_digest')
        return b
    data=list(csv.DictReader(io.StringIO(gzip.decompress(content).decode('utf-8-sig'))))
    blocks=collections.defaultdict(list)
    verified=set()
    excluded=collections.Counter()
    seen=set()
    for r in data:
        if r['metric']!='chlorophyll':
            continue
        if r['license'] not in ALLOWED or r['country'] not in ZONES:
            excluded['license_or_geography_pending']+=1
            continue
        if dt.datetime.fromisoformat(r['observed_by_utc'])>stamp or r['date']>str(stamp.date()):
            excluded['not_observed_at_snapshot']+=1
            continue
        if r['available_utc'] and dt.datetime.fromisoformat(r['available_utc'])>stamp:
            excluded['after_snapshot']+=1
            continue
        check(r['unit'] in ('µg/L','mg/m³') and r['spatial_status']=='within','field_unit_or_link')
        check(math.isfinite(float(r['value'])) and float(r['value'])>=0,'field_concentration')
        check(str(DAY(r['date']))==r['date'],'field_date')
        if r['source_file'] not in verified:
            source(r['source_file'])
            verified.add(r['source_file'])
        key=tuple(r[x] for x in ('hylak_id','station','date','time_local','depth_top_m','depth_bottom_m',
                                  'sampling','metric','value','unit','method'))
        if key in seen:
            excluded['duplicate_field']+=1
            continue
        seen.add(key)
        r.update(dataset='AlgaDoc-field',tz=ZONES[r['country']],datum='WGS84',
                 hydrolakes=int(r['hylak_id']),lon=float(r['lon']),lat=float(r['lat']))
        blocks[r['geometry_file']].append(r)
    for key,rows in sorted(blocks.items()):
        obj=json.loads(source(key))
        check(obj['spatialReference']['wkid']==4326 and not obj.get('exceededTransferLimit'),'station_crs')
        features={f['attributes']['Hylak_id']:f for f in obj['features']}
        for i in {r['hydrolakes'] for r in rows}:
            subset=[r for r in rows if r['hydrolakes']==i]
            feature=features[i]
            try:
                mask=contains(feature,[(r['lon'],r['lat']) for r in subset])
            except ValueError:
                excluded['invalid_ring']+=len(subset)
                continue
            path=lake_path(i)
            if not path.exists():
                save(path,feature)
            else:
                check(json.loads(path.read_bytes())['geometry']==feature['geometry'],'field_geometry_revision')
            for r,keep in zip(subset,mask):
                if keep:
                    yield r
                else:
                    excluded['outside']+=1
    audit['field_excluded']=dict(excluded)


def wqp_rows(stamp,audit):
    # WQP was screened at ingest for accepted/final, unqualified chlorophyll a.
    # Require full HydroLAKES containment again before any match is written.
    raw=(DATA/'AlgaDoc-stations.zip').read_bytes()
    audit['wqp_sha256']=op.digest(raw)
    seen=set()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        loc=json.loads(z.read('locations'))
        for name in sorted(z.namelist()):
            if not name.startswith('chlorophyll/'):
                continue
            lake=name.split('/')[1]
            for row in json.loads(z.read(name)):
                d,station,value,unit,depth,dep_unit,method,activity,fraction,time,tz=row
                i,site,y,x,datum=loc[station]
                check(i==lake and datum in ('WGS84','NAD83'),'WQP_link')
                if DAY(d)>stamp.date() or unit not in ('ug/l','ug/L','mg/m3'):
                    continue
                check(math.isfinite(value) and value>=0,'WQP_range')
                sid='WQP-'+op.digest(op.pack([i,row]))[:24]
                if sid in seen:
                    continue
                seen.add(sid)
                yield dict(dataset='WQP',id=sid,hydrolakes=int(i),country='United States',station=station,
                           station_kind='station',site=site,lon=x,lat=y,datum=datum,date=d,time_local=time,tz=tz,
                           depth_top_m=depth if dep_unit=='m' else '',depth_bottom_m='',sampling=fraction,
                           unit=unit,value=value,method=method,source_record=activity,flag='accepted_unqualified',
                           source='Water Quality Portal',source_url='https://www.waterqualitydata.us/',
                           license='local lookup only',available_utc='',observed_by_utc=stamp.isoformat())


def existing(rows,stamp,audit):
    days=collections.defaultdict(set)
    wanted={r['hydrolakes'] for r in rows}
    raw=(DATA/'AlgaDoc-measurements.zip').read_bytes()
    audit['measurements_sha256']=op.digest(raw)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for key in z.namelist():
            if '/' not in key:continue
            sensor,number=key.split('/',1)
            if sensor not in ('glcd','olci') or not number.isdigit() or int(number) not in wanted:
                continue
            for a in json.loads(z.read(key)):
                if a[0]<=str(stamp.date()) and a[1]>0 and math.isfinite(a[3]):
                    days[int(number),sensor].add(a[0])
    # Also use the full GLCD training archive and check ongoing OLCI daily updates.
    with zipfile.ZipFile(DATA/'AlgaDoc-GLCD.zip') as z:
        for key in z.namelist():
            if not key.isdigit() or int(key) not in wanted:continue
            a=np.frombuffer(z.read(key),dtype='<f4').reshape(3,-1).T
            for n,v,b in a[a[:,0]>=(DAY('2023-01-01')-DAY('2000-01-01')).days]:
                if math.isfinite(v):
                    days[int(key),'glcd'].add(str(DAY('2000-01-01')+dt.timedelta(days=int(n))))
    checked=0
    for folder in ('observations','supplement'):
        for p in (op.RAW/'olci'/folder).rglob('*.json'):
            try:
                if p.stat().st_mtime>stamp.timestamp(): continue
                r=json.loads(p.read_bytes())
                if not '2023-01-01'<=r['date']<=str(stamp.date()):continue
                for key,a in r['values'].items():
                    if int(key) in wanted and a[0]>=3 and math.isfinite(a[2]) and a[2]>=0:
                        days[int(key),'olci'].add(r['date'])
                checked+=1
            except (OSError,ValueError,KeyError):
                continue
    audit['olci_cache_files']=checked
    path=FIELD/'AlgaDoc-matches.csv.gz'
    if path.exists():
        content=path.read_bytes()
        audit['field_matches_sha256']=op.digest(content)
        for r in csv.DictReader(io.StringIO(gzip.decompress(content).decode('utf-8-sig'))):
            if r['metric']=='chlorophyll' and r['sensor'] in ('glcd','olci') and r['satellite_value']:
                days[int(r['hylak_id']),r['sensor']].add(r['date'])
    for r in rows:
        for s in ('glcd','olci'):
            series=days[r['hydrolakes'],s]
            r[s+'_day']=int(r['date'] in series)
            r[s+'_pm1']=int(any(str(DAY(r['date'])+dt.timedelta(days=j)) in series for j in (-1,0,1)))


def prepare():
    stamp=now()
    audit=dict(snapshot_utc=stamp.isoformat())
    rows=[*field_rows(stamp,audit),*wqp_rows(stamp,audit)]
    check(len({r['id'] for r in rows})==len(rows),'duplicate_ids')
    existing(rows,stamp,audit)
    sets=collections.defaultdict(list)
    for r in rows:
        sets[r['hydrolakes']].append(r)
    priority=[]
    for i,data in sorted(sets.items()):
        row=data[0]
        dates={r['date'] for r in data}
        gaps={r['date'] for r in data if not r['glcd_pm1'] and not r['olci_pm1']}
        priority.append(dict(hydrolakes=i,country=row['country'],dataset=row['dataset'],
            field_rows=len(data),stations=len({r['station'] for r in data}),days=len(dates),
            first=min(dates),last=max(dates),without_both_pm1=len(gaps),
            glcd_exact=len({r['date']for r in data if r['glcd_day']}),
            olci_exact=len({r['date']for r in data if r['olci_day']}),
            reserved=int(i in q.RESERVED)))
    audit.update(rows=len(rows),lakes=len(priority),field_days=sum(r['days'] for r in priority),
                 country_rows=dict(collections.Counter(r['country']for r in rows)),
                 gap_lake_days=sum(r['without_both_pm1']for r in priority))
    save(WORK/'AlgaDoc-stations.json.gz',dict(rows=rows,summary=priority,audit=audit))
    table(HERE/'AlgaDoc-station-priority.csv.gz',priority,list(priority[0]))
    print(audit)


if __name__=='__main__':
    prepare()
