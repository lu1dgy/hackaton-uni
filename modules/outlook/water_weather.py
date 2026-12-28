"""Separate early-warning quantities. Derived on the Lakes_cci observation scale."""
from .archive import iso
from .anomalies import TERMS
import numpy as np
INPUTS=['season_temp','recent_season_temp','temp_ref','latitude','sin','cos','season_chl_ratio','recent_season_ratio','season_turbidity','recent_season_turbidity','reference_p80']
PROPERTIES={'temperature':(2,'°C'),'chlorophyll':(1,'mg/m³'),'turbidity':(3,'NTU')}

def regressors(f,x,variable):
    # Partition a low-dimensional, physical seasonal control from changing weather.
    t=np.asarray(f['recent_season_temp'],float)
    slope=f['sin']*np.sign(f['latitude'])
    a=np.clip((t-15)/12,-2.5,2.5)
    b=np.clip((t-f['temp_ref'])/12,-2.5,2.5)
    base=t
    prev=f['season_temp']
    if variable=='turbidity':
        base,prev=f['recent_season_turbidity'],f['season_turbidity']
    if variable=='chlorophyll':
        base=f['recent_season_ratio']*f['reference_p80']
        prev=f['season_chl_ratio']*f['reference_p80']
    d=base-prev if variable=='temperature' else np.log((base+.1)/(prev+.1))
    level=base/20 if variable=='temperature' else np.log(base+.1)/3
    controls=np.stack([np.ones_like(a),a,b,slope,f['cos']*np.sign(f['latitude']),np.clip(d,-3,3),a*b,level],axis=-1)
    # Recent departures can have different effects in cold and warm lakes.
    x=np.asarray(x,dtype=float)
    short=x[...,[0,3,4,8,11,12]]
    signals=np.concatenate([x,short*a[...,None],short*b[...,None]],axis=-1)
    return np.concatenate([controls,signals],axis=-1),base

def amount(variable,base,delta):
    if variable=='temperature':return np.clip(base+delta,-2,45)
    return np.maximum(0,(base+.1)*np.exp(np.clip(delta,-3,3))-.1)

def forecast(f,x,when,w,reports):
    if x is None or len(x)!=len(TERMS) or not np.isfinite(x).all():return
    for key,(j,unit) in PROPERTIES.items():
        s=reports.get(key+str(w['lead']),{})
        if not s.get('enabled') or key in w.get('water_forecasts',{}):continue
        row,base=regressors(f,x,key)
        delta=float(row@np.asarray(s['weights']))
        val=float(amount(key,base,delta))
        if not np.isfinite(val):continue
        lo=max(-2 if key=='temperature' else 0,val-s['q80'])
        hi=min(45,val+s['q80']) if key=='temperature' else val+s['q80']
        w.setdefault('water_forecasts',{})[key]=dict(unit=unit,value=round(val,3),source='NASA POWER',
            baseline=round(float(base),3),input_date=iso(when-5),input_start=iso(when-32),
            interval80=[round(lo,3),round(hi,3)],test=s['test'],geographic_test=s['geographic'],
            target='Weekly median of available Lakes_cci daily lake means')
