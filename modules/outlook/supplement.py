"""Collect additional HydroLAKES sites without changing the original interior grid."""
from .forecast import read,DATA,CACHE
from .thermal import tiles,stac,process,write,BASE,read_points
from .spatial import utc
from .olci import ROOT,targets,catalogue,inspect_scene,scene_file
from .archive import day,iso
import datetime as dt,concurrent.futures as cf,time,logging,sys,json
from collections import Counter

def additional():
    base=read_points()
    return {k:p for k,p in {**read('station-interior'),**read('interior')}.items() if k not in base and p}

def aqua(points):
    groups=tiles(points)
    jobs=[]
    for k,m in sorted(groups.items(),key=lambda x:-len(x[1])):
        if (BASE/'pause').exists():return
        try:
            entries=stac(k,m)
            for j,d in enumerate(sorted(entries,reverse=True)):
                if d<'2023-01-01':continue
                dest=BASE/'supplement'/str(k[0])/f'{k[1]}_{d}.json'
                if dest.exists()and json.loads(dest.read_text()).get('checked')==len(m):continue
                priority=0 if j==0 else 1 if j<=2 else 2 if j%12==0 else 3 if j%4==0 else 4
                jobs.append((priority,-len(m),j,d,k,dest,entries[d],m))
        except Exception as e:print('catalogue',k,type(e).__name__)
    print(len(jobs),'tiles x dates')
    for n,(_,_,_,d,k,dest,item,m) in enumerate(sorted(jobs)):
        if (BASE/'pause').exists():return
        try:
            r=process(d,item,m)
            r['ids']=list(m)
            write(dest,r)
            if n%5==0:print(n,d,k,len(r['cells']))
        except Exception as e:print('failed',d,k,type(e).__name__);time.sleep(3)

def olci(points):
    sites=targets(points)
    done=set()
    print(len(sites),'regions')
    # Time-stratified scans; all comparisons remain within one instrument and lake.
    for last in [utc(),dt.date(2026,7,12),dt.date(2025,4,24),dt.date(2024,9,5),dt.date(2023,6,27)]:
        for i,x,y in sites:
            if (ROOT/'pause').exists():return
            try:
                files=catalogue(x,y,str(last-dt.timedelta(days=18)),str(last),20)
                selected=sorted(files,key=lambda s:(s['properties'].get('eo:cloud_cover')or 0))
                for s in selected:
                    if s['id']in done or s['bbox'][2]-s['bbox'][0]>85:continue
                    dest=ROOT/'supplement'/str(last.year)/scene_file(s).name
                    if dest.exists():continue
                    done.add(s['id'])
                    obj=inspect_scene(s,points)
                    obj['point_version']=len(points)
                    write(dest,obj)
                    print(len(done),i,obj['date'],len(obj['values']))
                    break
                time.sleep(3)
            except Exception as e:print('failed',i,type(e).__name__);time.sleep(10)

if __name__=='__main__':
    logging.disable(logging.ERROR)
    points=additional()
    print(len(points),'new lake grids')
    (olci if '--olci'in sys.argv else aqua)(points)
