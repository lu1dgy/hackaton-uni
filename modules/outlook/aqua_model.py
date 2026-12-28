"""Operational MYD11A2 estimates. Keep this target separate from weekly CCI predictions."""
import math
import numpy as np
from .archive import day,iso
from .updated import current

def target(when,h):
    # Match the midpoint of a complete composite to the forecast week.
    for s in range(when+h-3,when+h+4):
        year=iso(s)[:4]
        if (s-day(year+'-01-01'))%8==0 and iso(s+7)[:4]==year:return s
    return None

def inputs(raw,start,t,s,prev,lat):
    def air(first,n,col=0):
        j=first-start
        if j<0 or first+n-1>t-5:return float('nan')
        r=raw[j:j+n,col]
        return float(np.mean(r)) if len(r)==n else float('nan')
    def past(a):
        values=[air(a-10-round(365.2425*k),28)for k in range(1,6)]
        v=[x for x in values if math.isfinite(x)]
        return float(np.mean(v)) if len(v)>=2 else float('nan')
    d=day(prev[0]);temp=prev[3]
    assert 9<=t-d<=30 and s>t
    phase=2*math.pi*(s-day(iso(s)[:4]+'-01-01')+3)/365.2425
    climatology=past(s)
    delta=climatology-past(t-14)
    seven=air(t-11,7)
    month=air(t-25,21)
    long=air(t-64,60)
    a=math.cos(phase)*np.sign(lat)
    b=math.sin(phase)*np.sign(lat)
    f=[abs(lat)/50,a,b,climatology/10,delta/5,seven/10,month/10,long/10,
       air(t-25,21,2)/50,air(t-25,21,3)/4,(seven-month)/5,(month-long)/5]
    x=[temp/10,(temp-air(d-7,8))/5,(t-d-19)/10]
    return (f+x,climatology) if np.isfinite(f+x).all() else (None,None)


def prepare_weather(a,start,issue):
    result={}
    for h in (14,30):
        s=target(issue,h)
        if s is None:continue
        # Compute compact weather terms for eligible separate last observation dates.
        records={}
        for age in range(9,31):
            pos=issue-age-start
            if pos-7<0 or pos>=len(a):continue
            v=float(np.mean(a[pos-7:pos+1,0]))
            if math.isfinite(v):records[iso(issue-age)]=v
        if not records:continue
        result[str(h)]=dict(start=iso(s),air=records)
    return result

def predict(report,weather,obs,issue,lat):
    result=[]
    d=day(issue)
    prior=current('aqua',d,obs.get('aqua',{}))
    if not prior:return []
    for k,v in weather.items():
        spec=report[k]
        if not spec.get('enabled') or prior[0] not in v['air'] or not v.get('controls'):continue
        z=prior[3]
        signal=[z/10,(z-v['air'][prior[0]])/5,(d-day(prior[0])-19)/10]
        fv=v['controls']+signal
        temp=float(np.clip(np.dot(spec['weights'],fv)+spec['intercept'],-2,45))
        s=day(v['start'])
        q=spec['q80']
        result.append(dict(start=iso(s),end=iso(s+7),issued=issue,input_date=prior[0],input_mean=prior[3],
               value=round(temp,2),interval80=[round(max(-2,temp-q),2),round(min(45,temp+q),2)],
               source='MYD11A2 + NASA POWER',unit='°C',lead=int(k),history=v['history'],
               season_checked=iso(s+3)[5:7] in spec['checked_months']))
    return result
