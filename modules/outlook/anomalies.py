"""Local meteorological departures from past years. No future observations in an issue."""
from .archive import day,iso
import numpy as np
import math

VARS=['air','pressure','humidity','rain_sqrt','wind','wind_e','wind_n','wind_power_log']
TERMS=[f'{k}_{p}' for p in ('7d','previous21d') for k in VARS]
SCALE=np.array([5.,1.,15.,1.,2.,3.,3.,1.5])

def days_from_power(a):
    y=np.array(a,float)
    theta=np.deg2rad(y[:,4])
    return np.column_stack([y[:,0],y[:,5],y[:,2],np.sqrt(np.maximum(0,y[:,1])),y[:,3],
         y[:,3]*np.sin(theta),y[:,3]*np.cos(theta),np.log1p(np.maximum(y[:,3],0)**3)])

def sums(a):
    finite=np.isfinite(a)
    return np.vstack([np.zeros(a.shape[1]),np.cumsum(np.where(finite,a,0),axis=0)]),np.vstack([np.zeros(a.shape[1],dtype=int),np.cumsum(finite,axis=0)])

def mean(prefix,ends,n,minfrac=1):
    s,k=prefix
    lo=np.clip(ends-n,0,len(s)-1)
    hi=np.clip(ends,0,len(s)-1)
    count=k[hi]-k[lo]
    return np.where((count>=n*minfrac)&((hi-lo)[...,None]==n),(s[hi]-s[lo])/np.maximum(count,1),np.nan)

def contrasts(a,start,issues):
    """Recent week and preceding three weeks vs 43-day windows in up to five past years."""
    issues=np.atleast_1d(issues).astype(int)
    prefix=sums(days_from_power(a))
    # D-5 through D-11; D-12 through D-32.
    shifts=np.rint(np.arange(1,6)*365.2425).astype(int)
    out=[]
    for lag,length in [(5,7),(12,21)]:
        end=issues-start-lag+1
        actual=mean(prefix,end,length)
        mid=end-(length+1)//2
        earlier=mean(prefix,mid[:,None]-shifts+22,43,.8)
        counts=np.isfinite(earlier).sum(axis=1)
        norm=np.where(counts>0,np.nansum(earlier,axis=1)/np.maximum(1,counts),np.nan)
        out.append(np.clip((actual-norm)/SCALE,-3,3))
    return np.column_stack(out)

def probability(p,x,w):
    offset=math.log(max(.01,min(.99,p))/max(.01,min(.99,1-p)))
    return 1/(1+math.exp(-(offset+sum(float(a)*float(b) for a,b in zip(x,w)))))
