"""Serial, bounded download of public NASA GWM tables and candidate series."""
import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path
import re
import time
import unicodedata
from collections import Counter, defaultdict
from openpyxl import load_workbook
import requests

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CACHE = Path.home()/'.cache/algadoc/parallel/AlgaDoc-levels'
SITE = 'https://earth.gsfc.nasa.gov/gwm/'
HYDRO = 'https://services5.arcgis.com/caWDr9qv9f34KIAZ/arcgis/rest/services/HydroLAKES_Polygons/FeatureServer/0/query'
SHORE = CACHE.parents[1]/'research/shore'
LOCAL_SHORE = CACHE/'shore'
CATALOG = ROOT/'modules/outlook/data/AlgaDoc-outlook.csv'
TABLES = ('WATER-MONITOR.LakesReservoirs.10day.xlsx','WATER-MONITOR.LakesReservoirs.35day.xlsx')
CAP = 330_000_000

def sha(b):
    return hashlib.sha256(b).hexdigest()

def normalize(s):
    s = unicodedata.normalize('NFKD',str(s)).encode('ascii','ignore').decode('ascii').lower()
    s = re.sub(r'\b(?:lake|reservoir|dam|lago|laguna|lac|loch)\b|\s*\(\d+\)\s*$','',s)
    return re.sub('[^a-z0-9]', '', s)

def catalogue():
    with CATALOG.open(encoding='utf-8-sig') as f:
        records=list(csv.DictReader(f))
    ids={r['hydrolakes']:r for r in records}
    if len(ids)!=len(records) or not all(i.isdecimal() and int(i)>0 for i in ids):
        raise ValueError('Ambiguous or invalid HydroLAKES IDs')
    return ids

def target_rows():
    seen = set()
    for name in TABLES:
        file = CACHE/('AlgaDoc-'+name)
        w = load_workbook(file,read_only=True,data_only=True)
        for r in w.active.iter_rows(min_row=6,values_only=True):
            if not r[1] or r[6] not in (10,'27a','27b') or 'present' not in str(r[7]).lower():
                continue
            target = str(r[0]).zfill(6)
            if not re.fullmatch('[0-9]{6}',target):
                continue
            res = '10d' if r[6] == 10 else r[6]
            key = f'lake{target}.{res}.2.txt'
            if key in seen:
                raise ValueError('Duplicate NASA product '+key)
            seen.add(key)
            yield dict(file=key, target=target, name=r[1].strip(), region=r[3], country=r[4],
                       resolution=res, freeze=r[8], ice_start=r[9], ice_end=r[10],
                       advisories=[str(v).strip() for v in r[11:] if v], table=name)
        w.close()

def compromised(row):
    return any(re.search(r'desiccated|skims coastline|compromised.*(?:S3|S6|sen[t-])|potential tide',
                         s, re.I) for s in row['advisories'])

def candidates():
    names = defaultdict(set)
    for i, r in catalogue().items():
        for n in r['name'].split('/'):
            k = normalize(n)
            if k and not k.isnumeric():
                names[k].add(i)
    groups = defaultdict(list)
    for row in target_rows():
        key = normalize(row['name'])
        if key not in names or compromised(row):
            continue
        row['candidates'] = sorted(names[key],key=int)
        groups[row['region']].append(row)
    def order(r):
        return (bool(r['freeze']), len(r['advisories']), min(map(int,r['candidates'])),r['file'])
    groups = [sorted(g,key=order) for k,g in sorted(groups.items())]
    return [g[j] for j in range(max(map(len,groups),default=0)) for g in groups if j<len(g)]

def capacity(size):
    if sum(f.stat().st_size for f in CACHE.rglob('*') if f.is_file())+size > CAP:
        raise RuntimeError('Cache size limit')

def missing_geometry(session, rows):
    """Opt-in mirror for named candidates lacking a local WGS84 polygon."""
    ids={i for r in rows for i in r['candidates']}
    for directory in (SHORE,LOCAL_SHORE):
        for path in directory.glob('*.json.gz'):
            payload=json.loads(gzip.decompress(path.read_bytes()))
            if payload.get('spatialReference',{}).get('wkid')==4326 and not payload.get('exceededTransferLimit'):
                ids.difference_update(str(f['attributes']['Hylak_id']) for f in payload['features'])
    if not ids:
        return
    LOCAL_SHORE.mkdir(exist_ok=True)
    ids=sorted(ids,key=int)
    print('Missing HydroLAKES candidates',len(ids),flush=True)
    for start in range(0,len(ids),24):
        group=ids[start:start+24]
        where='Hylak_id IN ('+','.join(group)+')'
        params=dict(where=where,f='json',outSR=4326,outFields='Hylak_id',geometryPrecision=5,
                    maxAllowableOffset=.00125,returnGeometry='true')
        capacity(12_000_000)
        with session.get(HYDRO,params=params,timeout=(7,40),stream=True,allow_redirects=False) as res:
            res.raise_for_status()
            buf=bytearray()
            for chunk in res.iter_content(16384):
                if len(buf)+len(chunk)>12_000_000:raise ValueError('Oversize geometry')
                buf.extend(chunk)
        response=json.loads(buf)
        if (response.get('spatialReference',{}).get('wkid')!=4326 or response.get('exceededTransferLimit')
                or not response.get('features') or not all(str(t['attributes']['Hylak_id']) in group and
                t['geometry']['rings'] for t in response['features'])):
            raise ValueError('Invalid HydroLAKES response')
        path=LOCAL_SHORE/('AlgaDoc-'+sha(where.encode())[:15]+'.json.gz')
        temp=path.with_suffix('.part')
        temp.write_bytes(gzip.compress(buf,mtime=0))
        temp.replace(path)
        time.sleep(1)

def fetch(session, path, refresh):
    dest = CACHE/('AlgaDoc-'+path.split('/')[-1])
    if not refresh and dest.exists():
        return True
    capacity(600000)
    try:
        with session.get(SITE+path,timeout=(6,13),stream=True,allow_redirects=False) as res:
            if res.status_code in (403,429):
                raise SystemExit('Stopping on server refusal or rate limit')
            if res.status_code!=200:
                print('skipped',res.status_code,path,flush=True)
                return False
            body = bytearray()
            for chunk in res.iter_content(chunk_size=8192):
                if len(body)+len(chunk)>600000:
                    raise ValueError('Unexpected file size')
                body.extend(chunk)
            if path.endswith('xlsx'):
                if not body.startswith(b'PK'):raise ValueError('Unexpected table')
            elif b': Data Processing Version ID' not in body[:124] or b'Column 16:' not in body:
                raise ValueError('Unexpected product')
            tmp=dest.with_suffix('.part')
            tmp.write_bytes(body)
            tmp.replace(dest)
            return True
    except (requests.RequestException,ValueError) as e:
        print('skipped',type(e).__name__,path,flush=True)
        return False
    finally:
        time.sleep(.6)

if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit',type=int,default=100)
    parser.add_argument('--refresh',action='store_true')
    parser.add_argument('--missing-geometry',action='store_true',
                        help='Serially fetch only missing candidate HydroLAKES polygons to a private cache')
    args=parser.parse_args()
    CACHE.mkdir(parents=True,exist_ok=True)
    with requests.Session() as client:
        for filename in TABLES:
            if not fetch(client,'html/'+filename,args.refresh):raise SystemExit('Table unavailable')
        rows=candidates()
        print('Candidates',len(rows),Counter(r['region']for r in rows),flush=True)
        n=0
        for j,r in enumerate(rows[:max(0,args.limit)]):
            n+=int(fetch(client,'timeseries/'+r['file'],args.refresh))
            if (j+1)%20==0:print('Progress',j+1,n,flush=True)
        print('Retrieved',n)
        if args.missing_geometry:
            missing_geometry(client,rows[:max(0,args.limit)])
