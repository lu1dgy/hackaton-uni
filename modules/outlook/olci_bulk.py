"""Supplement whole-scene observations using the same WQSF mask and original lattice."""
import datetime as dt,gzip,json,time,tempfile,threading,concurrent.futures as cf
from collections import defaultdict,Counter
from pathlib import Path
import numpy as np,requests
from .olci import ROOT,KEYS,PREFIX,HOST,sas,inspect_scene,scene_file,write,utc
from .forecast import read
from .updated import eligibility
from .archive import day

def plan(points):
    taken={p.stem for part in ('observations','supplement','paired')for p in (ROOT/part).glob('**/*.json')}
    months=Counter()
    for part in ('observations','supplement'):
        for p in (ROOT/part).glob('*/*.json'):
            a=json.loads(p.read_bytes())
            months.update((k,a['date'][:7])for k in a['values'])
    items={}
    for p in sorted((ROOT/'catalogue').glob('*.json.gz')):
        if p.name.startswith('window-'):continue
        # First two dates were the first-pass schedule. Select only the remaining gaps.
        dates=set()
        for r in sorted(json.loads(gzip.decompress(p.read_bytes())),key=lambda x:x['properties'].get('eo:cloud_cover')or 0):
            date=r['properties']['datetime'][:10]
            if date<'2023-01-01' or date>str(utc()) or r['bbox'][2]-r['bbox'][0]>85:continue
            dates.add(date)
            if len(dates)<=2:taken.add(r['id']);continue
            if r['id'] not in taken:items[r['id']]=r
    xy={k:np.median(p[-1],axis=0) for k,p in points.items()if p and p[-1]}
    names=list(xy)
    x,y=np.array(list(xy.values())).T
    choices=defaultdict(list)
    for key,r in items.items():
        if key in taken:continue
        a,b,c,d=r['bbox']
        size=sum(r['assets'][k]['file:size']for k in KEYS)
        if size>16000000:continue
        cloud=float(r['properties'].get('eo:cloud_cover')or 0)
        month=r['properties']['datetime'][:7]
        ids=np.flatnonzero((a<=x)&(x<=c)&(b<=y)&(y<=d))
        missing=sum(months[(names[j],month)]==0 for j in ids)
        if missing<1:continue
        # Balance spatial and temporal spread rather than continuously selecting one dense tile.
        cell=(int((a+c)/28),int((b+d)/20),month[:4])
        priority=(1.08-cloud/100)**1.5*(missing**.7)/(1+size/6000000)
        choices[cell].append((priority,key))
    queue=[]
    for batch in choices.values():
        for pos,(score,key)in enumerate(sorted(batch,reverse=True)[:14]):
            queue.append((score/(pos+1)**1.25,key))
    return [items[k]for _,k in sorted(queue,reverse=True)]

def fetch(item,points):
    def download(key):
        asset=item['assets'][key];url=asset['href']
        if not url.startswith(PREFIX) or '?' in url or not 0<asset['file:size']<=16000000:raise ValueError('asset')
        r=requests.get(url+'?'+sas(HOST),allow_redirects=False,timeout=(9,42))
        if r.status_code==429:time.sleep(90)
        if r.status_code!=200 or len(r.content)!=asset['file:size']:raise IOError('incomplete asset')
        (folder/('t_'+key)).write_bytes(r.content)
        return len(r.content)
    with tempfile.TemporaryDirectory(dir=ROOT)as tmp:
        folder=Path(tmp)
        with cf.ThreadPoolExecutor(3)as pool:size=sum(pool.map(download,KEYS))
        result=inspect_scene(item,points,local=folder)
        result.update(bytes=size,requests=len(KEYS),point_version=len(points),priority='archive gap')
        return result

def run():
    points={**read('station-interior'),**read('interior')}
    queue=plan(points)
    end=dt.datetime(2026,12,28,4,54,tzinfo=dt.timezone.utc).timestamp()
    lock=threading.Lock()
    cnt=Counter()
    print('available',len(queue),len(points))
    def task(item):
        if (time.time()>end or cnt['bytes']>2500000000 or (ROOT/'pause').exists()
            or (ROOT/'pause-bulk').exists()):return
        path=scene_file(item)
        if path.exists() or (ROOT/'supplement'/path.parent.name/path.name).exists():return
        try:
            v=fetch(item,points)
            if path.exists():return
            d=day(v['date'])
            eligible=sum(eligibility('olci',d+3,[v['date'],*r])=='ok'for r in v['values'].values())
            write(path,v)
            with lock:
                cnt.update(bytes=v['bytes'],scenes=1,values=len(v['values']),eligible=eligible)
                if cnt['scenes']<=4 or cnt['scenes']%10==0:print(int(time.time()),dict(cnt))
        except Exception as exc:
            print('skip',item['id'],type(exc).__name__);time.sleep(4)
    with cf.ThreadPoolExecutor(2)as pool:list(pool.map(task,queue))
    print('complete',dict(cnt))
if __name__=='__main__':run()
