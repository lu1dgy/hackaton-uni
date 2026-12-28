"""Keep point, polygon and regional evidence separate."""
import datetime as dt
from functools import lru_cache
from pathlib import Path
import json
import numpy as np
from .forecast import read
from .archive import DATA,day,iso
from .spatial import utc

def inside(rings,lon,lat):
    # Even-odd intersections include islands without relying on winding order.
    valid=False
    for ring in rings:
        for (x,y),(u,v) in zip(ring,ring[1:]):
            if (y>lat)!=(v>lat) and lon<(u-x)*(lat-y)/(v-y)+x: valid=not valid
    return valid

def select_points(feature):
    rings=feature['geometry']['rings']
    xy=np.asarray([v for r in rings for v in r])
    west,south=xy.min(axis=0)
    east,north=xy.max(axis=0)
    def belongs(x,y):
        return west<=x<=east and south<=y<=north and inside(rings,x,y)
    alt=[]
    for key,(x,y,name,series) in read('ICESat2').items():
        if belongs(x,y) and series:
            alt.append(dict(idd=key,lat=y,lon=x,name=name,n=len(series),last=series[-1],previous=series[-2] if len(series)>1 else None))
    labs=[]
    for uid,v in read('NLA').items():
        if v.get('lat') and belongs(float(v['lon']),float(v['lat'])):
            labs.append(dict(uid=uid,**v))
    return {'icesat2_points':alt[:10],'icesat2_count':len(alt),'nla_visits':labs[:10],'nla_count':len(labs)}

def gauge(series):
    latest=max(series)
    point=series[latest]
    changes={}
    for h in [7,14,30]:
        then=iso(day(latest)-h)
        if then in series:changes[str(h)]=round(point-series[then],4)
    return dict(date=latest,level=point,changes=changes,n=len(series))

def evidence(i,feature=None):
    info=read('field')
    result={}
    if feature:result.update(select_points(feature))
    if i==1414:
        result.update(gauge=gauge(read('gauge')),field=info['geisha'],station='GEISHA · Station A')
    if i==9:
        result.update(field=info['erie'],station='GLERL · western basin',flow=dict(source='LEOFS',type='model',
            stations=info['currents']['LEOFS_stations'],end=info['currents']['LEOFS_end']))
    if i==6:
        b=read('ADCP')
        result['flow']=dict(source='NDBC 45026',type='buoy',depth=1,n=info['currents']['ADCP_samples'],
                           end=info['currents']['ADCP_last'],last=b['time_direction_deg_speed_ms'][0])
    return result
