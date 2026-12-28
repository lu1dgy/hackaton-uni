"""Collect Sentinel-3/CCI overlap. Select by co-observation counts, never by future values."""
import concurrent.futures as cf
import math,datetime as dt,time,sys,os
from collections import defaultdict,Counter
import numpy as np
from .olci import ROOT,read_points,scene_file,inspect_scene,catalogue,write
from .forecast import read,archive
from .archive import day,iso,load

def plan(points):
    zones=defaultdict(lambda:defaultdict(list))
    anchor={'1414','9','78','16','792','11','1261','1282','6'}
    for i,meta in read('lakes').items():
        if meta[5]<100 or not points.get(i) or len(points[i][-1])<10:continue
        x,y=points[i][-1][len(points[i][-1])//2]
        a=load(archive(),i)
        d=a[(a[:,0]>=day('2018-01-01')) & (a[:,7]>=30),0].astype(int)
        for t in d:
            zones[(int((x+180)//6),int((y+90)//6))][int(t)].append((i,x,y))
    ranks=[]
    for group,dates in zones.items():
        bins=defaultdict(list)
        for t,lakes in dates.items():
            date=iso(t)
            priority=any(v[0] in anchor for v in lakes)
            nodes=sorted(lakes,key=lambda a:a[0] not in anchor)
            bins[date[:7]].append((len(lakes)+priority*2,priority,date,nodes[0]))
        # Alternate time blocks within each zone, before repeating its best observed season.
        byyear=defaultdict(list)
        for month,v in bins.items():byyear[month[:4]].append(max(v))
        for v in byyear.values():v.sort(reverse=True)
        years=['2019','2021','2022','2018','2020']
        order=[byyear[y][j] for j in range(12) for y in years if j<len(byyear[y])]
        for idx,record in enumerate(order):
            n,primary,date,node=record
            # Mix dates across training, calibration, holdout, with additional geographic diversity.
            score=n**.4/(1+idx*.45)+(1.2 if primary and idx<12 else 0)
            ranks.append((score,date,node))
    return sorted(ranks,reverse=True)

def run(worker=0,parts=1):
    points=read_points()
    jobs=plan(points)[worker::parts]
    print('planned',len(jobs),jobs[0])
    for k,(_,date,(i,x,y)) in enumerate(jobs):
        if (ROOT/'pause-pairs').exists():break
        try:
            stamp=ROOT/'paired'/f'{i}_{date}.json'
            if stamp.exists():continue
            rows=catalogue(x,y,date,date,6)
            valid=[r for r in rows if r['bbox'][2]-r['bbox'][0]<85]
            if not valid:
                time.sleep(2);continue
            r=min(valid,key=lambda f:f['properties'].get('eo:cloud_cover') or 0)
            path=scene_file(r)
            if not path.exists():
                value=inspect_scene(r,points)
                value['point_version']=len(points)
                write(path,value)
                if k%5==0:print('done',k,date,len(value['checked']),len(value['values']))
            write(stamp,dict(scene=r['id']))
        except Exception as e:
            print('skip',k,date,type(e).__name__)
            time.sleep(60 if getattr(getattr(e,'response',None),'status_code',None)==429 else 5)
if __name__=='__main__':run(*map(int,sys.argv[1:]))
