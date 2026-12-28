"""Same-date empirical transfer from OLCI to CCI scale. Not a field measurement."""
import math
import numpy as np
from .watertrend import climatology
from .archive import day,iso
from .updated import current

def features(sample,season):
    _,n,size,chl,sd,med,tsm,tsd,tmed,*_=sample
    c,t,b=season
    return np.clip(np.array([1,math.log(.1+c),t/20,math.log(.1+b),math.log(chl+.1)-math.log(c+.1),
                 math.log(tsm+.1)-math.log(b+.1),sd/(chl+.1),tsd/(tsm+.1),n/size]),-5,5)

def convert(x,model):
    return float(max(0,np.exp(np.clip(x@model['weights'],-4,7))-.1))

def align(a,when,obs,mapping):
    row=current('olci',when,obs.get('olci',{}))
    if not row or len(a)<60:return
    seasonal=climatology(a,when,day(row[0]))
    if seasonal is None:return
    f=features(row,seasonal)
    estimates={}
    for name,spec in mapping.items():
        if not spec['enabled']:continue
        value=convert(f,spec)
        estimates[name]=dict(date=row[0],product='OLCI on Lakes_cci scale',estimate=round(value,3),unit='NTU' if name=='turbidity'else 'mg/m³',
            range80=[round(max(0,(value+.1)*math.exp(-spec['q80'])-.1),3),round((value+.1)*math.exp(spec['q80'])-.1,3)],
            geographic=spec['geographic'])
    return estimates or None
