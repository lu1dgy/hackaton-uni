"""NASA POWER daily gridded meteorology at catalogue coordinates. UTC, no substitution for ERA5."""
from .archive import DATA,CACHE,iso,day
from .forecast import read
from .spatial import utc
from .field import save
import numpy as np
import requests,json,gzip,datetime as dt,time,os,math,zipfile
from collections import defaultdict,Counter
KEYS=('T2M','PRECTOTCORR','RH2M','WS10M','WD10M','PS','ALLSKY_SFC_SW_DWN')
UNITS=('C','mm/day','%','m/s','Degrees','kPa','MJ/m^2/day')
ROOT=CACHE/'power'
URL='https://power.larc.nasa.gov/api/temporal/daily/point'
def targets():
    lakes=read('lakes')
    ids=['1414','9','16','11','78','792','1261','1282','1591','982','1361','1698','759']
    groups=defaultdict(list)
    for i,m in sorted(lakes.items(),key=lambda item:-item[1][5]):
        if i in ids:continue
        groups[m[2]].append(i)
    for count in range(max(map(len,groups.values()))):
        for _,records in sorted(groups.items()):
            if count<len(records):
                i=records[count]
                if lakes[i][5]>=60:ids.append(i)
    ids.extend(sorted(set(lakes)-set(ids),key=int))
    assert len(set(ids))==len(ids)==len(lakes)
    return ids

def fetch(session,i,start,end,timeout=(10,75)):
    position=read('lakes').get(str(i)) or read('more-lakes').get(str(i)) or read('optical-sites').get(str(i),[])[2:]
    if position:y,x=position[:2]
    else:
        station=read('field-index')[str(i)]
        y,x=station['y'],station['x']
    params=dict(parameters=','.join(KEYS),community='AG',longitude=x,latitude=y,format='JSON',
        start=start.replace('-',''),end=end.replace('-',''),**{'time-standard':'UTC'})
    res=session.get(URL,params=params,timeout=timeout)
    res.raise_for_status()
    msg=res.json()
    if msg['header']['time_standard']!='UTC':raise ValueError('Time basis')
    if tuple(msg['parameters'][k]['units']for k in KEYS)!=UNITS:raise ValueError('Unit mismatch')
    values=msg['properties']['parameter']
    days=sorted(values['T2M'])
    if len(days)!=day(end)-day(start)+1:raise ValueError('Dates missing')
    array=np.asarray([[values[k].get(d)for k in KEYS]for d in days],float)
    array[array==msg['header']['fill_value']]=np.nan
    if not np.isfinite(array).any():raise ValueError('No observations')
    if days[0]!=params['start'] or days[-1]!=params['end']:raise ValueError('Unexpected bounds')
    return dict(source=msg['header']['sources'],point=msg['geometry']['coordinates'],start=start,end=end),array
def acquire(extra=False,stations=False):
    ROOT.mkdir(parents=True,exist_ok=True)
    today=str(utc())
    with requests.Session()as client:
        indices=sorted(read('more-lakes'),key=int) if extra else targets()
        if stations:
            indices=sorted((set(read('field-index'))|set(read('optical-sites')))-set(read('lakes'))-set(read('more-lakes')),key=int)
        for j,i in enumerate(indices):
            if (ROOT/'pause').exists():break
            path=ROOT/(i+'.npz')
            if path.exists():continue
            try:
                start='2016-01-01' if extra or (not stations and read('lakes')[i][5]>=60) else '2023-01-01'
                meta,a=fetch(client,i,start,today)
                tmp=ROOT/(i+'.part')
                with tmp.open('wb')as f:np.savez_compressed(f,data=a.astype('f4'),meta=json.dumps(meta))
                tmp.replace(path)
                if j%10==0 or j<10:print('downloaded',j,i,a.shape,round(time.time()))
            except Exception as e:
                code=getattr(getattr(e,'response',None),'status_code',None)
                print('skipped',i,type(e).__name__,code)
                if code in (403,429):time.sleep(450)
                else:time.sleep(10)
            time.sleep(11 if extra or stations else 3)

def station(path):
    with np.load(path,allow_pickle=False)as z:
        return json.loads(str(z['meta'])),z['data'].astype(float)

def report(meta,a,count=None):
    days=day(meta['start'])+np.arange(len(a))
    good=days>=day('2023-01-01')
    latest={};metrics={}
    for j,key in enumerate(KEYS):
        idx=np.flatnonzero(good&np.isfinite(a[:,j]))
        if not len(idx):continue
        if count is not None:count[key]+=len(idx)
        latest[key]=iso(days[idx[-1]])
        v=a[idx[-1]-6:idx[-1]+1,j]
        if len(v)!=7 or not np.isfinite(v).all(): continue
        if key=='WD10M':
            direction=np.mean(np.exp(1j*np.deg2rad(v)))
            if abs(direction)<.2:continue
            value=float(np.rad2deg(np.angle(direction))%360)
        else:value=v.sum() if key in ('PRECTOTCORR','ALLSKY_SFC_SW_DWN') else v.mean()
        metrics[key]=round(value,3)
    window=[int(days[-50]),np.where(np.isfinite(a[-50:,:6]),a[-50:,:6].round(3).astype(object),None).tolist()]
    complete=days[good&np.isfinite(a[:,:6]).all(axis=1)]
    summary=dict(start=meta['start'],sources=meta['source'],through=latest,latest_seven=metrics,
                    complete_days=len(complete),complete_range=[iso(complete[0]),iso(complete[-1])] if len(complete) else [None,None])
    return summary,window

def online(key,issued):
    from .anomalies import contrasts
    d=day(issued)
    # Keep the 2016 origin of the full series unless that would exceed a decade.
    start=iso(max(day('2016-01-01'),d-4040))
    with requests.Session() as session:
        meta,data=fetch(session,key,start,issued,timeout=(5,18))
    data=data.astype('f4').astype(float)
    summary,window=report(meta,data)
    x=contrasts(data,day(start),[d])[0]
    if not np.isfinite(x).all():return None
    return dict(issued=issued,summary=summary,window=window,anomaly=x.round(5).tolist())

def package():
    out={};windows={};count=Counter()
    with zipfile.ZipFile(DATA/'AlgaDoc-POWER.zip','w',compression=zipfile.ZIP_STORED)as z:
        for p in sorted(ROOT.glob('*.npz')):
            meta,a=station(p)
            z.write(p,p.name)
            out[p.stem],windows[p.stem]=report(meta,a,count)
    save('power-summary',out)
    save('power-window',windows)
    print('stations',len(out),count)

if __name__=='__main__':
    import sys
    package() if '--package' in sys.argv else acquire('--supplement' in sys.argv,'--stations' in sys.argv)
