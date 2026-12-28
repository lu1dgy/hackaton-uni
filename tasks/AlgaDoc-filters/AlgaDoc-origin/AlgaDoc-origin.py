"""Verify the *source lake* of Oregon system 00304. No facility geometry or intake data is used."""
import argparse
from collections import Counter
import csv
from datetime import date,datetime,timedelta,timezone
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import re
import subprocess
import time
import zipfile
import shapely
from shapely.geometry import Polygon,Point,box

HERE=Path(__file__).resolve().parent
CACHE=Path.home()/'.cache/algadoc/parallel/AlgaDoc-filters/AlgaDoc-origin'
FILTERS=HERE.parent/'AlgaDoc-filters.json.gz'
REPORT=HERE/'AlgaDoc-origin.json'
CATALOGUE=HERE.parents[2]/'modules/outlook/data/AlgaDoc-outlook.csv'
USGS='https://hydro.nationalmap.gov/arcgis/rest/services/nhd/MapServer/12/query'
HYDRO='https://services5.arcgis.com/caWDr9qv9f34KIAZ/arcgis/rest/services/HydroLAKES_Polygons/FeatureServer/0/query'
STATE='https://www.oregon.gov/dsl/waterways/Documents/OregonOwnedWaterwaysListWebsite.pdf'
WQP='https://www.waterqualitydata.us/data/Result/search'
# Only documented ambient lake sites. No facility, operator or intake station requests.
SITES=('NALMS-F1152569','OREGONDEQ-13893-ORDEQ','OREGONDEQ-34391-ORDEQ',
       'OREGONDEQ-34395-ORDEQ','OREGONDEQ-13908-ORDEQ')
# Oregon State Lands, p. 3, "General Latitude & Longitude" for the lake itself.
POINT=(-124.100384,43.915365)
BOUNDS=(-124.15,43.87,-124.04,43.96)
WATER='Woahink Lake'
PWS='00304'
KEY='110704'

def require(ok,label):
    if not ok:raise ValueError(label)

def path(name):
    return CACHE/('AlgaDoc-'+name)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def urls(last):
    import requests
    def url(base,**parameters):
        return requests.Request('GET',base,params=parameters).prepare().url
    def arc(base,**kwargs):return url(base,f='json',outSR=4326,**kwargs)
    fields='Hylak_id,Lake_name,Country,Lake_area,Lake_type'
    spatial=dict(inSR=4326,spatialRel='esriSpatialRelIntersects',outFields=fields,returnGeometry='true')
    quality=dict(siteid=';'.join(SITES),mimeType='csv',zip='yes')
    return {
        'Oregon-waterways.pdf':STATE,
        'nhd.json':arc(USGS,where="GNIS_NAME='Woahink Lake'",returnGeometry='true',
                       outFields='PERMANENT_IDENTIFIER,GNIS_ID,GNIS_NAME,AREASQKM,FTYPE'),
        'point.json':arc(HYDRO,geometry=','.join(map(str,POINT)),geometryType='esriGeometryPoint',**spatial),
        'extent.json':arc(HYDRO,geometry=','.join(map(str,BOUNDS)),geometryType='esriGeometryEnvelope',**spatial),
        'name.json':arc(HYDRO,where="UPPER(Lake_name) LIKE '%WOAHINK%'",returnGeometry='false',outFields=fields),
        'lake-control.zip':url(WQP,**quality,startDateHi='12-31-2022'),
        'lake-results.zip':url(WQP,**quality,startDateLo='01-01-2023',startDateHi=last.strftime('%m-%d-%Y')),
    }

def fetch(links):
    import requests
    CACHE.mkdir(parents=True,exist_ok=True)
    with requests.Session() as session:
        for name,url in links.items():
            with session.get(url,timeout=(8,40),stream=True,allow_redirects=False) as response:
                require(response.status_code==200,'no public response '+name)
                data=bytearray()
                for chunk in response.iter_content(16384):
                    require(len(data)+len(chunk)<4_000_000,'response too large')
                    data.extend(chunk)
            if name.endswith('.json'):
                require('features' in json.loads(data),'invalid public geometry')
            elif name.endswith('.pdf'):
                require(data.startswith(b'%PDF'),'unrecognized state document')
            else:
                require(zipfile.is_zipfile(io.BytesIO(data)),'invalid WQP archive')
            tmp=path(name).with_suffix('.part')
            tmp.write_bytes(data)
            tmp.replace(path(name))
            time.sleep(1)

def state_point():
    doc=path('Oregon-waterways.pdf')
    try:
        import pypdf
        text=pypdf.PdfReader(doc).pages[2].extract_text()
    except ImportError:
        runtime=Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3'
        text=subprocess.check_output([str(runtime),'-B','-c',
            'import pypdf,sys;print(pypdf.PdfReader(sys.argv[1]).pages[2].extract_text())',str(doc)],text=True)
    matches=re.findall(r'Woahink Lake\s+Lane\s+([0-9.]+),\s*(-[0-9.]+)',text)
    require(len(matches)==1 and tuple(map(float,matches[0][::-1]))==POINT,'state lake coordinate mismatch')
    return Point(*POINT)

def features(name):
    response=json.loads(path(name+'.json').read_bytes())
    require(not response.get('exceededTransferLimit') and 'features' in response,'truncated response')
    if name!='name':
        require(response['spatialReference']['wkid']==4326 and response['geometryType']=='esriGeometryPolygon',
                'geometry type or CRS')
    return response['features']

def polygon(feature):
    rings=feature['geometry']['rings']
    require(all(len(r)>3 and r[0]==r[-1] for r in rings),'ring closure')
    poly=Polygon(rings[0],rings[1:])
    require(poly.is_valid and not poly.is_empty,'invalid outline')
    return poly

def project(lon,lat):
    # Spherical Lambert azimuthal equal-area centered on the general lake reference point.
    center_x,center_y=map(math.radians,POINT)
    phi=math.radians(lat)
    diff=math.radians(lon)-center_x
    c,s=math.cos(center_y),math.sin(center_y)
    a,b=math.cos(phi),math.sin(phi)
    factor=6371008.8*math.sqrt(2/(1+s*b+c*a*math.cos(diff)))
    return factor*a*math.sin(diff),factor*(c*b-s*a*math.cos(diff))

def equal_area(poly):
    rings=[[project(x,y) for x,y in r.coords]for r in [poly.exterior,*poly.interiors]]
    result=Polygon(rings[0],rings[1:])
    require(result.is_valid,'projection changed geometry')
    return result

def geometry():
    reference=state_point()
    named=features('nhd')
    require(len(named)==1,'ambiguous USGS waterbody name')
    attrs=named[0]['attributes']
    require(attrs['GNIS_NAME']==WATER and attrs['FTYPE']==390 and attrs['GNIS_ID']=='01152569'
            and attrs['PERMANENT_IDENTIFIER']=='124284152','USGS identity')
    outline=polygon(named[0])
    require(box(*BOUNDS).contains(outline) and outline.contains(reference),'lake reference outside named lake')
    lake=equal_area(outline)
    require(abs(lake.area/1e6-attrs['AREASQKM'])<.03,'USGS area inconsistency')
    one=features('point')
    require(len(one)==1 and str(one[0]['attributes']['Hylak_id'])==KEY,'ambiguous HydroLAKES point lookup')
    record=one[0]['attributes']
    require(record['Country']=='United States of America' and record['Lake_type']==1,'type or country mismatch')
    require(not record['Lake_name'].strip() and not features('name'),'HydroLAKES name changed, review required')
    local=features('extent')
    choices={}
    for f in local:
        k=str(f['attributes']['Hylak_id'])
        require(k not in choices,'duplicate HydroLAKES ID')
        native=polygon(f)
        projected=equal_area(native)
        intersection=lake.intersection(projected).area
        choices[k]=dict(contains_lake_reference=native.contains(reference),
                        share_of_named_lake=round(intersection/lake.area,6),
                        share_of_hydrolakes=round(intersection/projected.area,6))
        if k==KEY:
            require(polygon(one[0]).equals(native) and native.contains(reference),'geometry mismatch')
            require(abs(projected.area/1e6-record['Lake_area'])<.03,'HydroLAKES area inconsistency')
            require(projected.boundary.distance(Point(0,0))>100,'lake reference too near mapped boundary')
            require(intersection/lake.area>.75 and intersection/projected.area>.95,'insufficient overlap')
        else:require(intersection==0 and not native.intersects(reference),'ambiguous second candidate')
    require(KEY in choices,'target missing from neighbourhood query')
    return dict(official_name=WATER,state='Oregon',county='Lane',country='USA',
                usgs_gnis_id=attrs['GNIS_ID'],usgs_nhd_id=attrs['PERMANENT_IDENTIFIER'],
                usgs_area_km2=attrs['AREASQKM'],hydrolakes_area_km2=record['Lake_area'],
                hydrolakes_name=None,national_name_hits=len(named),point_hits=len(one),candidate_overlaps=choices,
                area_method='Local spherical Lambert azimuthal equal-area, R=6371008.8 m')

def quality(name,start,stop):
    by_site={k:[] for k in SITES}
    with zipfile.ZipFile(path(name)) as z:
        require(len(z.infolist())==1 and z.infolist()[0].file_size<15_000_000,'WQP archive layout')
        with io.TextIOWrapper(z.open(z.namelist()[0]),encoding='utf-8-sig')as f:
            reader=csv.DictReader(f)
            require({'MonitoringLocationIdentifier','ActivityStartDate'}.issubset(reader.fieldnames),'WQP fields')
            for row in reader:
                stamp=date.fromisoformat(row['ActivityStartDate'])
                k=row['MonitoringLocationIdentifier']
                require(k in by_site and start<=stamp<=stop,'WQP site/date scope')
                by_site[k].append(str(stamp))
    if name=='lake-control.zip':
        require(all(by_site.values()),'not all five ambient site IDs returned positive control results')
    return dict(rows=sum(map(len,by_site.values())),sites={k:dict(rows=len(v),first=min(v,default=None),
                    last=max(v,default=None))for k,v in by_site.items()})

def build(issued):
    last=issued-timedelta(days=1)
    links=urls(last)
    evidence=geometry()
    history=quality('lake-control.zip',date.min,date(2022,12,31))
    fresh=quality('lake-results.zip',date(2023,1,1),last)
    require(fresh['rows']==0,'New WQP data available. Review these observations before comparison.')
    package=json.loads(gzip.decompress(FILTERS.read_bytes()))
    plant=package['systems'][PWS]
    require(plant['source_name']==WATER and plant['source_type']=='lake' and plant['state']=='Oregon'
            and plant['inventory']==f'https://yourwater.oregon.gov/inventory.php?pwsno={PWS}','water source changed')
    with CATALOGUE.open(encoding='utf-8-sig')as f:
        ids={r['hydrolakes']for r in csv.DictReader(f)}
    return dict(schema='AlgaDoc-origin/1',issued=str(issued),metric=13,system_id=PWS,
        source_hydrolakes_id=KEY,relation='source_waterbody_only',source_name=WATER,
        filter_rows=len(plant['rows']),filter_import_sha256=sha(FILTERS.read_bytes()),
        outlet_observations_are_ambient=False,ambient_observations_added=0,matched_raw_filter_pairs=0,
        inventory=plant['inventory'],catalogue_contains_source=KEY in ids,geometry=evidence,
        ambient_search=dict(start='2023-01-01',end=str(last),selected_results=fresh,pre_2023_control=history),
        geometry_attribution='HydroLAKES, Messager et al. (2016), CC BY 4.0. USGS NHD. Oregon Department of State Lands.',
        evidence_urls=links)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fetch',action='store_true',help='Download only seven public lake reference files')
    parser.add_argument('--write',action='store_true',help='Write or refresh the independent link evidence')
    opt=parser.parse_args()
    if opt.fetch:
        fetch(urls(datetime.now(timezone.utc).date()-timedelta(days=1)))
    if opt.write:
        require(opt.fetch or not REPORT.exists(),'refresh the WQP query before changing the release date')
        data=build(datetime.now(timezone.utc).date())
        tmp=REPORT.with_suffix('.part')
        tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
        tmp.replace(REPORT)
    else:
        data=json.loads(REPORT.read_bytes())
        rebuilt=build(date.fromisoformat(data['issued']))
        require(rebuilt==data,'evidence changed')
    print(KEY,data['geometry']['candidate_overlaps'],data['catalogue_contains_source'])
    print('Ambient site records since 2023 / earlier control',data['ambient_search']['selected_results']['rows'],
          data['ambient_search']['pre_2023_control']['rows'])
