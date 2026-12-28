"""Local AlgaDoc outlook endpoints. A slow image mosaic cannot block the statistical forecast."""
from pathlib import Path
import os,sys,threading,time,math,datetime as dt,json,tempfile
from functools import lru_cache
from urllib.parse import parse_qs
from concurrent.futures import ThreadPoolExecutor
from collections import OrderedDict
import requests

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
enabled=(ROOT/'modules/outlook/data/AlgaDoc-water-models.json.gz').is_file()
if enabled:
    from modules.outlook import spatial,live as monitoring
    from modules.outlook.archive import day,iso
    from modules.outlook.forecast import evaluate,read,DATA,utc
    from modules.outlook.field import LEVEL
    from modules.outlook.evidence import evidence,gauge
    from modules.outlook.sources import meteo

WORK=ThreadPoolExecutor(1,thread_name_prefix='AlgaDoc-map')
CONDITIONS=threading.BoundedSemaphore(3)
LOCK=threading.Lock()
JOBS=OrderedDict()

def single(q,key):
    if len(q[key])!=1:raise ValueError('Duplicate parameter')
    return q[key][0]
def lake_id(s):
    if isinstance(s,bool) or not str(s).isdigit() or not 0<int(s)<=1427688: raise ValueError('Invalid HydroLAKES identifier')
    return int(s)
def point(q):
    lat,lon=[float(single(q,k)) for k in ('lat','lon')]
    if not (-90<=lat<=90 and -180<=lon<=180):raise ValueError('Invalid point')
    return round(lat,5),round(lon,5)

@lru_cache(18)
def polygon(i):
    f=spatial.lake(i=i)
    if f['attributes']['Hylak_id']!=i:raise LookupError()
    return f

def save(path,payload):
    path.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile('w',dir=path.parent,delete=False) as f:
        json.dump(payload,f,allow_nan=False,separators=(',',':'))
    Path(f.name).replace(path)

def cached(path,seconds,fn):
    if path.exists() and time.time()-path.stat().st_mtime<seconds:
        return json.loads(path.read_text())
    value=fn()
    save(path,value)
    return value

def measurements(i,root):
    path=root/f'{i}-map.json'
    if path.is_file():return json.loads(path.read_text())
    return read('spatial-'+str(i)) if (DATA/f'AlgaDoc-spatial-{i}.json').is_file() else None

def mosaic(i,root):
    f=polygon(i)
    result=spatial.run(f)
    if not (result['optical'] or result['thermal']):
        return dict(state='empty',failures=result['failures'])
    previous=measurements(i,root)
    if previous:
        for field in ('thermal','optical'):
            if previous.get(field) and not result.get(field):
                for key in (['thermal'] if field=='thermal' else ['optical','recent','season','seasonal','change_days','change_per_day','grid']):
                    if key in previous: result[key]=previous[key]
                if field=='optical':
                    result['optical_retrieved']=previous.get('optical_retrieved',previous.get('retrieved'))
                result.setdefault('retained',[]).append(field)
    save(root/f'{i}-map.json',result)
    from modules.outlook.ndci import review
    ndci=review(i,utc().isoformat(),read('point'),read('optical-history').get(str(i)),read('optical-audit')['as_of'],result)
    return dict(state='ready',spatial=result,evidence=evidence(i,f),ndci_review=ndci)

def map_request(i,root,start):
    with LOCK:
        job=JOBS.get(i)
        if job and job[1].done() and start and time.monotonic()-job[0]>1800:
            del JOBS[i]
            job=None
        if not job:
            if not start: return 404,dict(state='unknown')
            if sum(not f.done() for _,f in JOBS.values())>=2:return 429,dict(state='busy')
            while len(JOBS)>16:
                JOBS.pop(next(k for k,(_,f) in JOBS.items() if f.done()))
            job=JOBS[i]=(time.monotonic(),WORK.submit(mosaic,i,root))
        if not job[1].done():return 202,dict(state='running')
        try:return 200,job[1].result()
        except Exception:return 503,dict(state='source_error')

def lookup(query,directory,body=None):
    if not enabled:return 503,dict(error='Outlook data unavailable')
    root=directory/'outlook'
    try:
        if body is not None:
            if set(body)!={'lake_id'}:raise ValueError()
            return map_request(lake_id(body['lake_id']),root,True)
        q=parse_qs(query,strict_parsing=True,max_num_fields=6,keep_blank_values=True)
        if set(q)-{'lake_id','lat','lon','date','conditions','map','refresh','series'}:raise ValueError()
        if 'map' in q:
            return map_request(lake_id(single(q,'lake_id')),root,False)
        date=single(q,'date') if 'date' in q else utc().isoformat()
        if iso(day(date))!=date or not '2021-01-01'<=date<=utc().isoformat():raise ValueError()
        if 'lake_id' in q:
            i=lake_id(single(q,'lake_id'))
            feature=None
        else:
            feature=spatial.lake(*point(q))
            i=lake_id(feature['attributes']['Hylak_id'])
        if date!=utc().isoformat():
            if date>'2022-11-25':raise ValueError()
            return 200,evaluate(i,date)
        if 'series' in q:
            if q.get('series')!=['1']:raise ValueError()
            return 200,monitoring.series(i,monitoring.refresh(i,root))
        if 'refresh' in q and q['refresh']!=['1']:raise ValueError()
        if 'conditions' in q and q['conditions']!=['1']:raise ValueError()
        if 'refresh' in q and 'conditions' in q:raise ValueError()
        update=monitoring.refresh(i,root,'refresh' in q)
        live=q.get('conditions')==['1']
        climate=weather=None
        failed=[]
        field=evidence(i,feature)
        if live:
            if not CONDITIONS.acquire(blocking=False):return 429,dict(error='Weather service busy')
            try:
                meta=read('lakes').get(str(i)) or read('more-lakes').get(str(i)) or read('optical-sites').get(str(i),[])[2:]
                if not meta:meta=read('flow-sites').get(str(i)) or read('test-index').get(str(i),{}).get('marker')
                if not meta and str(i)in read('field-index'):
                    sample=read('field-index')[str(i)]
                    meta=[sample['y'],sample['x']]
                if meta:coords=meta[:2]
                elif 'lat' in q:coords=point(q)
                else:coords=None
                if coords:
                    def attempt(tag,fn):
                        try:return cached(root/f'{date}-{i}-{tag}.json',21600,fn)
                        except Exception:
                            failed.append(tag)
                            return None
                    weather=attempt('ec46',lambda:meteo(*coords))
                    climate=attempt('era5',lambda:meteo(*coords,iso(day(date)-34),iso(day(date)-7)))
                    if i==1414:
                        level=attempt('gauge',lambda:gauge({r['Survey_Date'][:10]:r['Kinneret_Level'] for r in requests.get(LEVEL,timeout=12).json()['result']['records']}))
                        if level:field['gauge']=level
            finally:CONDITIONS.release()
        result=evaluate(i,date,weather,climate,measurements(i,root),update,
                        live_enso='refresh' in q or bool(os.getenv('VERCEL')))
        return 200,dict(**result,evidence=field,unavailable=failed)
    except (KeyError,ValueError,TypeError,OverflowError):
        return 400,dict(error='Choose a valid lake ID, coordinates or replay date')
    except LookupError:
        return 404,dict(error='No unique lake polygon at these coordinates')
    except (requests.RequestException,OSError):
        return 503,dict(error='Lake catalogue unavailable')
