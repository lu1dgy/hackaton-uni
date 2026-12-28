"""Near-real-time Sentinel-3 water retrieval, no image color inversion or cross-lake borrowing."""
import math,io,re,json,threading,time,datetime as dt
from pathlib import Path
import numpy as np
import requests,h5py
from .thermal import sas,write,read_points
from .spatial import LAND,utc
from .sources import CACHE

HOST='sentinel3euwest/sentinel-3'
PREFIX='https://sentinel3euwest.blob.core.windows.net/sentinel-3/OLCI/'
PRODUCT='sentinel-3-olci-wfr-l2-netcdf'
KEYS=('tie-geo-coordinates','wqsf','chl-nn','tsm-nn')
BAD={'INVALID','CLOUD','CLOUD_AMBIGUOUS','CLOUD_MARGIN','SNOW_ICE','COASTLINE','COSMETIC',
     'SUSPECT','HISOLZEN','SATURATED','HIGHGLINT','WHITECAPS','ADJAC','AC_FAIL','OCNN_FAIL','CLOUD_SHADOW','MEGLINT'}
ROOT=CACHE/'olci'

class RangeFile(io.RawIOBase):
    """Bounded HDF5 range reader for one known public Azure asset."""
    def __init__(self,asset,session,deadline=None):
        self.deadline=deadline
        self.href=asset['href']
        if not self.href.startswith(PREFIX):raise ValueError('Unexpected storage origin')
        self.size=int(asset['file:size'])
        if not 0<self.size<200_000_000:raise ValueError('Asset exceeds limits')
        self.pos=0
        self.blocks=[]
        self.session=session
        self.bytes=0
        self.calls=0
    def readable(self):return True
    def seekable(self):return True
    def seek(self,offset,whence=0):
        self.pos=[0,self.pos,self.size][whence]+offset
        return self.pos
    def tell(self):return self.pos
    def readinto(self,b):
        lo=self.pos
        hi=min(self.size,lo+len(b))
        if hi<=lo:return 0
        for base,data in self.blocks:
            if base<=lo and base+len(data)>=hi:break
        else:
            base=max(0,min(lo,self.size-24576))
            end=min(self.size,max(base+24576,hi))
            if self.deadline and (time.monotonic()>self.deadline or self.calls>=65):raise TimeoutError('Observation budget')
            token=sas(HOST)
            timeout=(8,40)
            if self.deadline:
                left=self.deadline-time.monotonic()
                if left<=0:raise TimeoutError('Observation budget')
                timeout=(min(8,left/2),min(12,left/2))
            r=self.session.get(self.href+'?'+token,headers={'Range':f'bytes={base}-{end-1}'},timeout=timeout,allow_redirects=False)
            if r.status_code!=206 or len(r.content)!=end-base:raise IOError(f'Range unavailable ({r.status_code})')
            data=r.content
            self.calls+=1;self.bytes+=len(data)
            self.blocks.append((base,data))
        b[:hi-lo]=data[lo-base:hi-base]
        self.pos=hi
        return hi-lo

def localize(lat,lon,ys,xs,sx):
    # Nearest tie node in a small index, then an affine sub-cell inversion at full row spacing.
    # One tie point every 64 columns. Verify by forward bilinear interpolation.
    step=12
    lat0=np.mean(lat)
    c=max(.12,math.cos(math.radians(lat0)))
    nodes=np.column_stack([lat[::step].ravel(),lon[::step].ravel()*c])
    if len(ys)>250:
        from scipy.spatial import cKDTree
        _,idx=cKDTree(nodes).query(np.column_stack([ys,xs*c]))
    else:
        idx=np.array([np.argmin((nodes[:,0]-y)**2+(nodes[:,1]-x*c)**2) for x,y in zip(xs,ys)])
    y=(idx//lat.shape[1])*step
    x=idx%lat.shape[1]
    yr=y.astype(float);xr=x.astype(float)
    def interpolate(a,yy,xx):
        u=np.clip(xx.astype(int),0,a.shape[1]-2)
        v=np.clip(yy.astype(int),0,a.shape[0]-2)
        dx=xx-u;dy=yy-v
        p=a[v,u];q=a[v,u+1];r=a[v+1,u];s=a[v+1,u+1]
        return (p*(1-dx)+q*dx)*(1-dy)+(r*(1-dx)+s*dx)*dy,(q-p)*(1-dy)+(s-r)*dy,(r-p)*(1-dx)+(s-q)*dx
    for _ in range(3):
        b,bx,by=interpolate(lat,yr,xr)
        a,ax,ay=interpolate(lon,yr,xr)
        det=ax*by-bx*ay
        det=np.where(np.abs(det)>1e-9,det,1)
        xr=np.clip(xr+((xs-a)*by-(ys-b)*ay)/det,0,lat.shape[1]-1)
        yr=np.clip(yr+((ys-b)*ax-(xs-a)*bx)/det,0,lat.shape[0]-1)
    y=np.rint(yr).astype(int);x=np.rint(xr*sx).astype(int)
    dy=interpolate(lat,y,x/sx)[0]-ys
    dx=interpolate(lon,y,x/sx)[0]-xs
    err=np.hypot(dy,dx*np.cos(np.radians(ys)))*111.2
    return y,x,err<.32

def samples(ds,y,x):
    a=np.empty(len(y),ds.dtype)
    h,w=ds.chunks or ds.shape
    tile=y//h*100+x//w
    for code in np.unique(tile):
        row,col=divmod(int(code),100)
        mask=tile==code
        small=ds[row*h:(row+1)*h,col*w:(col+1)*w]
        a[mask]=small[y[mask]%h,x[mask]%w]
    return a

def inspect_scene(item,points,local=None,deadline=None,*,marine_only=False):
    west,south,east,north=item['bbox']
    if east-west>85:raise ValueError('Dateline scene')
    xx=[];yy=[];ids=[];counts={}
    for i,v in points.items():
        if not v or not v[-1]:continue
        x,y=v[-1][0]
        if not west-6<=x<=east+6 or not south-6<=y<=north+6:continue
        for x,y in v[-1]:
            if west<=x<=east and south<=y<=north:
                xx.append(x);yy.append(y);ids.append(i);counts[i]=len(v[-1])
    result=dict(scene=item['id'],date=item['properties']['datetime'][:10],values={},checked=[],bytes=0,requests=0)
    if not ids:return result
    with requests.Session() as session:
        def open_file(key):
            if local:return h5py.File(local/('t_'+key),'r')
            stream=RangeFile(item['assets'][key],session,deadline)
            return h5py.File(stream,'r')
        with open_file(KEYS[0]) as f:
            lat,lon=[f[k][:]*float(f[k].attrs['scale_factor'][0]) for k in ('latitude','longitude')]
            sx=int(f.attrs['ac_subsampling_factor'][0])
        y,x,on=localize(lat,lon,np.array(yy),np.array(xx),sx)
        ids=np.asarray(ids)[on]
        if not len(ids):return result
        result['checked']=np.unique(ids).tolist()
        y=y[on];x=x[on]
        with open_file('wqsf') as f:
            ds=f['WQSF']
            flags={k:int(v) for k,v in zip(ds.attrs['flag_meanings'].decode().split(),ds.attrs['flag_masks'])}
            if not {'INVALID','CLOUD','WATER','INLAND_WATER','OCNN_FAIL'}<=flags.keys():raise ValueError('Unrecognized QA')
            bad=sum(v for k,v in flags.items() if k in BAD)
            w=samples(ds,y,x)
            if marine_only:
                # A coastal search must never count a nearby lake, shore or tidal flat.
                bad |= flags['LAND'] | flags['INLAND_WATER'] | flags['COASTLINE'] | flags['ADJAC']
                bad |= flags.get('TIDAL',0) | flags.get('UNCORR_GLINT',0)
                good=((w&bad)==0)&((w&flags['WATER'])!=0)
            else:
                good=((w&bad)==0)&(((w&flags['INLAND_WATER'])!=0)|(((w&flags['WATER'])!=0)&((w&flags['LAND'])==0)))
        if good.sum()<3:return result
        y,x,ids=y[good],x[good],ids[good]
        cols=[]
        for key,name in [('chl-nn','CHL_NN'),('tsm-nn','TSM_NN')]:
            with open_file(key) as f:
                var=f[name]
                raw=samples(var,y,x)
                if not str(var.attrs['units']).lower().startswith(("b'lg","'lg",'lg')):raise ValueError('Unknown log scale')
                if marine_only and var.attrs['units'] not in {
                    'CHL_NN': (b'lg(re mg.m-3)', 'lg(re mg.m-3)'),
                    'TSM_NN': (b'lg(re g.m-3)', 'lg(re g.m-3)'),
                }[name]:raise ValueError('Unexpected marine product units')
                v=10.**(raw*float(var.attrs['scale_factor'][0])+float(var.attrs['add_offset'][0]))
                v[raw==var.attrs['_FillValue'][0]]=np.nan
                cols.append(v)
        for i in np.unique(ids):
            which=(ids==i)&np.isfinite(cols[0])&np.isfinite(cols[1])
            _,uniq=np.unique(y[which]*10000+x[which],return_index=True)
            if len(uniq)<3 or len(uniq)<.1*counts[i]:continue
            vals=[a[which][uniq] for a in cols]
            result['values'][str(i)]=[len(uniq),counts[i],*[round(float(v),5) for a in vals for v in (a.mean(),a.std(),np.median(a))]]
    return result

def catalogue(lon,lat,start,end,limit=100,*,deadline=None):
    q=dict(collections=PRODUCT,bbox=f'{lon-.0001},{lat-.0001},{lon+.0001},{lat+.0001}',
           datetime=f'{start}T00:00:00Z/{end}T23:59:59Z',limit=limit,
           fields='id,bbox,properties.datetime,properties.eo:cloud_cover,'+','.join(f'assets.{k}.{s}' for k in KEYS for s in ('href','file:size')))
    for attempt in range(3):
        timeout=(8,35)
        if deadline is not None:
            left=deadline-time.monotonic()
            if left<=0:raise TimeoutError('Catalogue budget')
            timeout=(min(8,left/2), min(35,left/2))
        res=requests.get(LAND,params=q,timeout=timeout)
        if res.status_code!=429 or limit<=6 or deadline is not None:break
        time.sleep(85+attempt*30)
    res.raise_for_status()
    return [r for r in res.json()['features'] if set(KEYS)<=set(r.get('assets',{}))]

def targets(points):
    # Cover different geographic blocks before spending more requests in a well sampled one.
    primary=['1414','9','78','16','1282','1261','792','11','6']
    groups={}
    for i,v in points.items():
        if not v or not v[-1]:continue
        x,y=v[-1][len(v[-1])//2]
        key=(int((x+180)//8),int((y+90)//7))
        groups.setdefault(key,[]).append((i,x,y))
    seq=[(i,*points[i][-1][len(points[i][-1])//2]) for i in primary if points.get(i) and points[i][-1]]
    for g,values in sorted(groups.items(),key=lambda kv:-len(kv[1])):
        if not any(x[0] in primary for x in values):
            seq.append(values[0])
    return seq

def scene_file(item):
    key=item['id']
    if not re.fullmatch('[A-Za-z0-9_.-]{1,165}',key):raise ValueError('Scene id')
    return ROOT/'observations'/item['properties']['datetime'][:4]/(key+'.json')

def harvest(points,priority=False,workers=4):
    import concurrent.futures as cf
    targets_=targets(points)
    if priority:targets_=targets_[:9]
    print('sources',len(targets_),len(points),flush=True)
    done=set()
    def plan(t):
        i,lon,lat=t
        if not priority and i in ('1414','9','78','16','1282','1261','792','11','6'):return []
        jobs=[]
        selected=dates
        if len(dates)>1 and not priority:
            # Geographically interleave archive years rather than finishing one entire year first.
            shift=int(i)%len(dates)
            selected=[dates[(shift+round_no)%len(dates)]]
        for d in selected:
            key=ROOT/'catalogue'/f'{i}_{d}.json.gz'
            try:
                if key.exists():
                    import gzip
                    rows=json.loads(gzip.decompress(key.read_bytes()))
                else:
                    current=dt.date.fromisoformat(d)
                    before=(current-dt.timedelta(days=14 if priority else 21)).isoformat()
                    time.sleep(2.8)
                    rows=catalogue(lon,lat,before,d,18)
                    if rows:write(key,rows)
                # Source-level cloudiness only affects download priority. Actual admission uses WQSF.
                seen=set()
                for r in sorted(rows,key=lambda x:(x['properties'].get('eo:cloud_cover') or 0)):
                    dat=r['properties']['datetime'][:10]
                    if dat in seen or r["bbox"][2]-r["bbox"][0]>85:continue
                    seen.add(dat)
                    path=scene_file(r)
                    if not path.exists(): jobs.append((len(seen),path,r))
                    if len(seen)>=limit:break
            except Exception as exc: print('source_error',i,d,type(exc).__name__,flush=True)
        return jobs
    def process(task):
        idx,(_,path,r)=task
        if (ROOT/'pause').exists():return
        try:
            value=inspect_scene(r,points)
            value.pop('bytes',None);value.pop('requests',None)
            value['point_version']=len(points)
            write(path,value)
            if idx<6 or idx%10==0:print('done',idx,value['date'],len(value['checked']),len(value['values']),round(time.time()),flush=True)
        except Exception as e:
            print('failure',idx,r['id'][:20],type(e).__name__,flush=True)
            time.sleep(1)
    today=utc()
    if priority:
        dates_=[today.isoformat()]+[dt.date(y,m,22).isoformat() for m in (6,1,9,4,12,7,2,10,5,11,3,8) for y in (2026,2024,2022,2020,2025,2023,2021,2019) if dt.date(y,m,22)<today-dt.timedelta(days=15)]
        batches=[(dates_[:1],6),(dates_[1:9],2)]+[(dates_[j:j+8],1) for j in range(9,len(dates_),8)]
    else:
        dates_=[today.isoformat()]+[dt.date(y,m,23).isoformat() for m in (7,2,9,5,11,4,8,1,6,12,3,10) for y in (2026,2024,2022,2025,2023,2021,2020) if dt.date(y,m,23)<today-dt.timedelta(days=15)]
        y=[x for x in dates_[1:] if x[:4] in ('2023','2024','2025','2026')]
        batches=[(dates_[:1],2)]+[(y[j:j+4],1) for j in range(0,len(y),4) for _ in range(4)]
    for index,(dates,limit) in enumerate(batches):
        round_no=(index-1)%4
        if (ROOT/'pause').exists():break
        jobs=[]
        with cf.ThreadPoolExecutor(3) as p:
            for items in p.map(plan,targets_):
                for task in items:
                    _,path,r=task
                    if path not in done:
                        done.add(path);jobs.append(task)
        jobs.sort(key=lambda x:x[0])
        print('batch',dates[0],len(jobs),flush=True)
        with cf.ThreadPoolExecutor(workers) as p:list(p.map(process,enumerate(jobs)))

if __name__=='__main__':
    import sys,os
    harvest(read_points(),'--priority' in sys.argv,int(os.getenv('ALGADOC_OLCI_WORKERS','4')))
