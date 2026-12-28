"""Bounded secondary GLCD transfers with original Zenodo digest and daily checks."""
import concurrent.futures as cf,datetime as dt,hashlib,json,shutil,time,threading,os
from pathlib import Path
import numpy as np,requests
from .modis import CACHE,RECORD,ingest,day
from .forecast import read
LOCK=threading.Lock()
DIRECTORY=CACHE/'AlgaDoc-GLCD-additional'
FINISH=dt.datetime(2026,12,28,4,49,tzinfo=dt.timezone.utc).timestamp()
def collect(first,files):
    key=f'{first:07}-{first+99:07}.tar.zst'
    obj=files[key]
    if not obj['links']['self'].startswith(RECORD+'/files/'):raise ValueError('Unexpected host')
    p=DIRECTORY/key
    stamp=CACHE/f'processed-{first}.json'
    primary=CACHE/'transfer-parts'/key
    def stop():
        return (time.time()>=FINISH or stamp.exists() or primary.exists() or (CACHE/'pause-modis').exists()
                or shutil.disk_usage(CACHE).free<5_200_000_000)
    for k in range(8):
        if stop():return
        pos=p.stat().st_size if p.exists() else 0
        if pos==obj['size']:break
        try:
            print(first,'opening',pos,'of',obj['size'],int(time.time()))
            with requests.get(obj['links']['self'],headers={'Range':f'bytes={pos}-'} if pos else {},timeout=(20,95),stream=True)as res:
                if res.status_code==429:
                    time.sleep(max(90,int(res.headers.get('Retry-After',180))));continue
                res.raise_for_status()
                if pos and (res.status_code!=206 or not res.headers.get('Content-Range','').startswith('bytes '+str(pos)+'-')):raise IOError('invalid resume')
                with p.open('ab')as f:
                    for chunk in res.iter_content(512*1024):
                        if stop():return
                        f.write(chunk)
                        if f.tell()//len(chunk)%200==0:print(first,'received',f.tell(),int(time.time()))
            if p.stat().st_size==obj['size']:break
        except (requests.RequestException,IOError)as exc:print(first,'retry',type(exc).__name__);time.sleep(20*(k+1))
    if stop():return
    with p.open('rb') as f:
        if 'md5:'+hashlib.file_digest(f,'md5').hexdigest()!=obj['checksum']:raise ValueError('checksum')
    with LOCK:
        if stop():return
        print(first,'verified',int(time.time()))
        ingest(p)
        tally={}
        for i in range(first,first+100):
            path=CACHE/'modis'/f'{i}.npz'
            if not path.exists():continue
            with np.load(path,allow_pickle=False)as o:
                a=o['days']
                assert np.isfinite(a).all() and (np.diff(a[:,0])>0).all() and (a[:,3]>=3).all()
                u=int((a[:,0]>=day('2023-01-01')).sum())
                if u:tally[str(i)]=u
        assert tally
        print(first,'finish',len(tally),sum(tally.values()),len(set(tally)&set(read('lakes'))),int(time.time()))
        stamp.write_text(json.dumps([key,obj['checksum'],obj['size']]))
        p.unlink()
def run():
    DIRECTORY.mkdir(exist_ok=True)
    r=requests.get(RECORD,timeout=30);r.raise_for_status()
    files={v['key']:v for v in r.json()['files']}
    with cf.ThreadPoolExecutor(3)as pool:
        jobs={pool.submit(collect,n,files):n for n in (1101,601,1301,1201,701,1501,1601,801,901)}
        for f in cf.as_completed(jobs):
            if f.exception():print(jobs[f],type(f.exception()).__name__,str(f.exception())[:48])
if __name__=='__main__':run()
