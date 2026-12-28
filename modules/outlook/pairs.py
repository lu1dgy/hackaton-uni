"""Stratified overlap sample of MYD11A2. Sampling uses geography and dates, no target values."""
from .thermal import BASE,tiles,read_points,gzip,json,write,process,logging,cf,time
import numpy as np

def run():
    logging.disable(logging.ERROR)
    groups=tiles(read_points())
    jobs=[]
    for k,mapping in groups.items():
        p=BASE/('%s_%s.json.gz'%k)
        if not p.exists():continue
        entries=json.loads(gzip.decompress(p.read_bytes()))
        if len(mapping)<3:continue
        for j,d in enumerate(sorted(entries)):
            if d>='2023' or d<'2018':continue
            period=int(d[5:7])
            if j%12!=0:continue
            path=BASE/'rows'/str(k[0])/f'{k[1]}_{d}.json'
            if path.exists():continue
            # Alternate years and shift seasonal coverage because years have 46 composites.
            slot=(j//12)%4
            jobs.append((slot,-len(mapping),j%19,k,d,path,entries[d],mapping))
    def handle(item):
        idx,(_,_,j,k,t,path,obs,m)=item
        if (BASE/'pause').exists() or (BASE/'pause-pairs').exists() or path.exists():return
        try:
            r=process(t,obs,m)
            write(path,r)
            if idx%15==0:print('done',idx,k,t,len(r['cells']))
        except Exception as e:
            print('failed',k,t,type(e).__name__)
            time.sleep(4)
    print(len(jobs))
    with cf.ThreadPoolExecutor(2) as pool:list(pool.map(handle,enumerate(sorted(jobs))))
if __name__=='__main__':run()
