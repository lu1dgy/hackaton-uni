"""AlgaDoc MYD11A2 QA-screened, fixed interior cells. Composites carry both dates."""
import os,logging,json,concurrent.futures as cf,gzip,time,threading,math
from collections import defaultdict
from datetime import date,timedelta
from pathlib import Path
import numpy as np
import requests,rasterio
from .sources import CACHE,DATA
from .spatial import LAND,utc
from .archive import iso,day

BASE=CACHE/'temp'
LOCK=threading.Lock()
TOKENS={}
def sas(host):
    with LOCK:
        until,value=TOKENS.get(host,(0,''))
        if until<time.time():
            r=requests.get('https://planetarycomputer.microsoft.com/api/sas/v1/token/'+host,timeout=(9,25))
            r.raise_for_status()
            value=r.json()['token']
            TOKENS[host]=(time.time()+1200,value)
        return value

def write(path,data):
    path.parent.mkdir(exist_ok=True,parents=True)
    p=path.with_suffix(f'.{os.getpid()}.{threading.get_ident()}.tmp')
    b=json.dumps(data,allow_nan=False,separators=(',',':')).encode()
    p.write_bytes(gzip.compress(b,mtime=0) if path.suffix=='.gz' else b)
    p.replace(path)

def read_points():
    p=CACHE/'interior.json'
    if p.exists():return json.loads(p.read_text())
    return json.loads(gzip.decompress((DATA/'AlgaDoc-interior.json.gz').read_bytes()))

def tiles(points):
    # Cell centres on the original MODIS sinusoidal lattice, not resampled WGS84.
    groups=defaultdict(lambda:defaultdict(set))
    for i,v in points.items():
        if not v or not v[0]: continue
        for lon,lat in v[0]:
            x=int((180+lon*math.cos(math.radians(lat)))*120)
            y=int((90-lat)*120)
            groups[(x//1200,y//1200)][i].add((y%1200,x%1200))
    return groups

def stac(tile,mapping):
    h,v=tile
    path=BASE/f'{h}_{v}.json.gz'
    if path.exists() and time.time()-path.stat().st_mtime<21600:
        return json.loads(gzip.decompress(path.read_bytes()))
    row,col=next(iter(next(iter(mapping.values()))))
    lat=90-(1200*v+row+.5)/120
    lon=((1200*h+col+.5)/120-180)/math.cos(math.radians(lat))
    q=dict(collections='modis-11A2-061',bbox=f'{lon-.0001},{lat-.0001},{lon+.0001},{lat+.0001}',
           datetime='2018-01-01T00:00:00Z/'+utc().isoformat()+'T23:59:59Z',limit=1000,
           fields='id,properties.datetime,properties.platform,assets.LST_Day_1km.href,assets.QC_Day.href')
    for attempt in range(3):
        time.sleep(2)
        res=requests.get(LAND,params=q,timeout=(10,80))
        if res.status_code!=429:break
        time.sleep(80)
    res.raise_for_status()
    entries={}
    for a in res.json()['features']:
        if not a['id'].startswith('MYD11A2.') or f'.h{h:02}v{v:02}.' not in a['id']:continue
        d=time.strftime('%Y-%m-%d',time.strptime(a['id'].split('.')[1][1:],'%Y%j'))
        assets=[a['assets'][k]['href'] for k in ('LST_Day_1km','QC_Day')]
        if not all(s.startswith('https://modiseuwest.blob.core.windows.net/modis-061-cogs/MYD11A2/') for s in assets):continue
        entries[d]=[a['id'],*assets]
    if not entries:raise ValueError('empty')
    write(path,entries)
    return entries

def pixels(uri,x,y):
    # Only read blocks with actual lake points. Always read the source resolution, including QA.
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',GDAL_HTTP_TIMEOUT='40',
                GDAL_HTTP_CONNECTTIMEOUT='10',GDAL_HTTP_MAX_RETRY='1',GDAL_HTTP_RETRY_DELAY='1',
                CPL_VSIL_CURL_USE_HEAD='NO',GDAL_HTTP_MULTIRANGE='YES'):
        with rasterio.open(uri+'?'+sas('modiseuwest/modis-061-cogs')) as f:
            if f.shape!=(1200,1200):raise ValueError('Bad grid')
            data=np.zeros(len(x),int)
            byblock=y//512*3+x//512
            for n in np.unique(byblock):
                offset_x=int(n%3)*512
                offset_y=int(n//3)*512
                sel=byblock==n
                raw=f.read(1,window=rasterio.windows.Window(offset_x,offset_y,min(512,1200-offset_x),min(512,1200-offset_y)))
                data[sel]=raw[y[sel]-offset_y,x[sel]-offset_x]
    return data

def process(key,obs,sites):
    yy=[];xx=[];spans={}
    for i,coords in sites.items():
        if not coords:continue
        y,x=zip(*sorted(coords))
        spans[i]=slice(len(yy),len(yy)+len(coords))
        yy.extend(y);xx.extend(x)
    x=np.array(xx);y=np.array(yy)
    src,temp_url,flags_url=obs
    q=pixels(flags_url,x,y)
    # Mandatory QA 00, data quality 00, reported LST error <=2K, valid range.
    valid=((q&15)==0)&((q>>6)<=1)
    if not valid.any():return dict(id=src,cells={},checked=len(sites))
    t=pixels(temp_url,x,y)*.02-273.15
    valid&=(t>=-2)&(t<=45)
    rows={}
    for i,sl in spans.items():
        a=t[sl][valid[sl]]
        if len(a):rows[i]=[round(float(a.sum()),4),round(float(a@a),5),len(a),len(t[sl])]
    return dict(id=src,cells=rows,checked=len(sites))

def run(sample=False,workers=4):
    logging.disable(logging.ERROR)
    groups=tiles(read_points())
    if sample:groups={k:v for k,v in groups.items() if set(v)&{'1414','1261','1282','78','9','16','792','11'}}
    print('tiles',len(groups))
    jobs=[]
    def catalogue(pair):
        k,mapping=pair
        try:
            d=stac(k,mapping)
        except Exception as e:
            print('catalogue',k,type(e).__name__);return
        dates=sorted(d,reverse=True)
        main=any(s in mapping for s in ('1414','78','9','16','1261','1282','11','792'))
        for j,t in enumerate(dates):
            latest=(utc()-date.fromisoformat(t)).days
            month=int(t[5:7])
            # Cover world first. Then regular quarters, alternating months and overlap years.
            if j==0:order=0
            elif j<=2:order=1
            elif j%4==0 and month in [1,4,7,10] and t>='2023':order=3
            elif j%4==0 and t>='2023':order=5
            elif j%8==0 and t<'2023':order=6
            elif main:order=7
            elif t>='2023':order=10
            else:continue
            if main and order>1:order=2 if j%4==0 else 4
            path=BASE/'rows'/str(k[0]) / f'{k[1]}_{t}.json'
            if path.exists():
                try:
                    if json.loads(path.read_text()).get('checked')==len(mapping):continue
                except ValueError:pass
            jobs.append((order,-len(mapping),j,k,t,path,d[t],mapping))
    with cf.ThreadPoolExecutor(2)as p:list(p.map(catalogue,sorted(groups.items(),key=lambda z:-len(z[1]))))
    print('jobs',len(jobs))
    def handle(task):
        index,(order,n,j,k,t,path,obs,m)=task
        if (BASE/'pause').exists():return
        try:
            r=process(t,obs,m)
            write(path,r)
            if index%15==0 or index<8:print('done',index,k,t,len(r['cells']),'of',-n)
        except Exception as e:
            print('failed',k,t,type(e).__name__)
            time.sleep(2)
    with cf.ThreadPoolExecutor(workers)as p:list(p.map(handle,enumerate(sorted(jobs))))
if __name__=='__main__':
    import sys
    run('--priority' in sys.argv, int(os.getenv('ALGADOC_TEMP_WORKERS','4')))
