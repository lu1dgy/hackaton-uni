"""WQP co-location, strict exclusion of unverified datums and shoreline points."""
from collections import defaultdict,Counter
import json,io,zipfile,gzip,csv,math,datetime as dt,tarfile
from pathlib import Path
import numpy as np
from .archive import DATA,CACHE
from .wqp import VARIABLES
from .field import raw,save

STONE='https://www.ncei.noaa.gov/archive/archive-management-system/OAS/bin/prd/jquery/download/276941.2.2.tar.gz'
def erie():
    with tarfile.open(fileobj=io.BytesIO(raw('stone.tar.gz',STONE))) as t:
        b=t.extractfile(next(k for k in t.getnames() if 'May2025.csv' in k)).read()
    rows=list(csv.reader(io.StringIO(b.decode('latin-1'))))
    out=[rows[0]]
    for row in rows[1:]:
        if not any(row):continue
        row[3]=dt.datetime.strptime(row[3],'%m/%d/%Y').date().isoformat()
        out.append(row)
    save('Stone',out)
    v=[row for row in out[1:] if row[3]>='2023-01-01']
    return dict(samples=len(out)-1,post2022=len(v),through=max(r[3]for r in v),chlorophyll=sum(bool(r[14]) for r in v),microcystin=sum(bool(r[12]) for r in v))

def rows_of(name):
    with gzip.open(CACHE/'wqp'/(name+'.csv.gz'),'rt',encoding='utf-8') as f:
        yield from csv.DictReader(f)

def match():
    import shapely
    ring_ids=[]
    shapes=[]
    for path in (CACHE/'shore').glob('*.gz'):
        obj=json.loads(gzip.decompress(path.read_bytes()))
        for f in obj['features']:
            i=str(f['attributes']['Hylak_id'])
            for ring in f['geometry']['rings']:
                if len(ring)<4:continue
                p=shapely.Polygon(ring)
                x,y,a,b=p.bounds
                if x> -52 or a< -179 or b<15 or y>76 or a-x>60:continue
                if not p.is_valid:p=p.buffer(0)
                if not p.is_empty:ring_ids.append(i);shapes.append(p)
    tree=shapely.STRtree(shapes)
    stations={}
    for r in rows_of('locations'):
        datum=r['HorizontalCoordinateReferenceSystemDatumName']
        if datum not in ('WGS84','NAD83'):continue
        try:
            x=float(r['LongitudeMeasure']);y=float(r['LatitudeMeasure'])
        except ValueError:continue
        if not (-180<=x<=180 and -90<=y<=90):continue
        pt=shapely.Point(x,y)
        ids=Counter(ring_ids[j] for j in tree.query(pt,predicate='within'))
        candidates=[i for i,n in ids.items()if n%2]
        if len(candidates)!=1:continue
        i=candidates[0]
        # Conservative angular exclusion, covers simplified boundaries and datum uncertainty.
        if any(shapes[j].boundary.distance(pt)<.0015 for j in tree.query(pt.buffer(.002)) if ring_ids[j]==i):continue
        stations[r['MonitoringLocationIdentifier']]=[i,r['MonitoringLocationName'],y,x,datum]
    return stations

def package():
    pointfile=CACHE/'wqp/station-link.json'
    shore_files=(CACHE/'shore').glob('*.gz')
    if not pointfile.exists() or any(p.stat().st_mtime>pointfile.stat().st_mtime for p in shore_files):
        links=match()
        if not links:raise ValueError('No verified WQP stations')
        pointfile.write_text(json.dumps(links,ensure_ascii=False))
    stations=json.loads(pointfile.read_text())
    print('stations',len(stations))
    audit={'assigned_stations':len(stations),'Stone':erie()}
    support=defaultdict(dict)
    tmp=CACHE/'wqp/field.zip'
    with zipfile.ZipFile(tmp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        z.writestr('locations',json.dumps(stations,ensure_ascii=False))
        for name in VARIABLES:
            p=CACHE/'wqp'/(name+'.csv.gz')
            if not p.exists() or not p.stat().st_size: continue
            out=defaultdict(list)
            n=0
            unit_counts=Counter()
            for r in rows_of(name):
                n+=1
                code=r['MonitoringLocationIdentifier']
                if code not in stations: continue
                i=stations[code][0]
                val,unit=r['ResultMeasureValue'],r['ResultMeasure/MeasureUnitCode']
                if unit not in {'turbidity':('FNU','FTU','NTU'),'chlorophyll':('ug/l','ug/L','mg/m3'),'secchi':('ft','m','cm','in'),'temperature':('deg C','deg F','C','degC')}[name]:continue
                if not val or not unit or r['ResultStatusIdentifier'] not in ('Final','Accepted','Validated'):continue
                if r['ResultDetectionConditionText'] or r['MeasureQualifierCode']:continue
                try:
                    v=float(val)
                    d=dt.date.fromisoformat(r['ActivityStartDate'])
                except ValueError: continue
                if not math.isfinite(v) or (name!='temperature' and v<0) or not dt.date(2023,1,1)<=d<=dt.datetime.now(dt.timezone.utc).date():continue
                row=[str(d),code,v,unit,r['ActivityDepthHeightMeasure/MeasureValue'],r['ActivityDepthHeightMeasure/MeasureUnitCode'],
                     r['ResultAnalyticalMethod/MethodIdentifier'],r['ActivityIdentifier'],r['ResultSampleFractionText'],r['ActivityStartTime/Time'],r['ActivityStartTime/TimeZoneCode']]
                out[i].append(row)
                unit_counts[unit]+=1
            for i,values in out.items():
                values.sort()
                support[i][name]=dict(n=len(values),stations=len({v[1]for v in values}),start=values[0][0],through=values[-1][0],latest=values[-1][:7],days=len(set(v[0] for v in values)),units=dict(Counter(v[3]for v in values)))
                z.writestr(f'{name}/{i}',json.dumps(values,separators=(',',':')))
            audit[name]=dict(raw=n,lakes=len(out),matched=sum(unit_counts.values()),units=dict(unit_counts))
            print(name,audit[name])
    tmp.replace(DATA/'AlgaDoc-stations.zip')
    (DATA/'AlgaDoc-stations.json').write_text(json.dumps(support,ensure_ascii=False,indent=1))
    (DATA/'AlgaDoc-station-audit.json').write_text(json.dumps(audit,indent=1))
if __name__=='__main__':package()
