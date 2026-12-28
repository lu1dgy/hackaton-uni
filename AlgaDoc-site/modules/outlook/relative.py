"""Single relative optical term, evaluated only within one lake and product."""
import math
from statistics import median
from .archive import day
from .updated import current

def deviation(v,age,previous):
    if len(previous)<3 or not 3<=age<=30:return
    ratio=math.log((v+.1)/(median(previous)+.1))
    return max(-2.,min(2.,ratio))*(1-(age-3)/36)

def adjusted(p,x,beta):
    if p<=0 or p>=1:return p
    return 1/(1+math.exp(-(math.log(p/(1-p))+beta*x)))

def apply_relative(spec,reference,when,obs,w):
    if not spec.get('enabled') or w.get('mode')!='season' or w.get('product'):return
    row=current('olci',when,obs.get('olci',{}))
    if not row:return
    xs={d:v for d,v in reference if day(d)<when-30}
    for r in obs.get('olci',{}).get('tail',[]):
        if day(r[0])<when-30 and r[1]>=max(3,r[2]*.25) and .01<=r[3]<=300:xs[r[0]]=r[3]
    age=when-day(row[0])
    x=deviation(row[3],age,list(xs.values()))
    if x is None:return
    w.update(mode='olci',method='Sentinel-3 relative change + season',input_date=row[0],input_age=age,input_n=row[1],
        input_mean=row[3],optical_reference_days=len(xs),probability=round(adjusted(w['rolling_baseline'],x,spec['coefficient']),5),
        local_test=None,validation=spec['geographic'],benchmark=spec['geographic'],sensor_test=spec['test'])
    w.setdefault('sensor_checks',{})['olci']='eligible'
