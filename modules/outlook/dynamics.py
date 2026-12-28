"""Eawag Alplakes lake models. Preserve their grid cells, UTC timestamps and non-observational status."""
import datetime as dt,hashlib,json,math
from collections import Counter,defaultdict
from pathlib import Path
from shapely import Polygon,Point,make_valid
from .alplakes_collect import ROOT, API
from .forecast import utc,DATA,read
from .field import save

def water_polygon(m):
    response=json.loads((ROOT/'coast'/(m['polygon']+'.json')).read_bytes())
    row,=[v for v in response['features'] if str(v['attributes']['Hylak_id'])==m['id']]
    polygon=Polygon()
    for ring in row['geometry']['rings']:
        polygon=polygon.symmetric_difference(make_valid(Polygon(ring)))
    if not polygon.contains(Point(m['lon'],m['lat'])):raise ValueError('Point is outside its lake')
    return polygon

def vectors(a,location,as_of):
    if not water_polygon(location).contains(Point(a['lng'],a['lat'])):return
    depth=a['depth']['data']
    distance=a['distance']['data']
    if not (a['depth']['unit']==a['distance']['unit']=='m' and 0<depth<=2 and 0<=distance<=500):return
    u,v=[a['variables'][k]for k in ('u','v')]
    if u['unit']!=v['unit'] or u['unit']!='m/s' or not u['description'].startswith('Eastward')or not v['description'].startswith('Northward'):return
    output=[];windows=defaultdict(list)
    for stamp,x,y in zip(a['time'],u['data'],v['data'],strict=True):
        t=dt.datetime.fromisoformat(stamp)
        if t.utcoffset()!=dt.timedelta(0):raise ValueError('Timezone')
        if x is None or y is None or not 0<=math.hypot(x,y)<=10:continue
        if t.date()>=as_of+dt.timedelta(days=4):continue
        output.append([stamp,x,y])
        if t.date()>as_of:windows[t.date().isoformat()].append((x,y))
    if not output:return
    assert [r[0]for r in output]==sorted(set(r[0]for r in output))
    summary=[]
    for date,points in sorted(windows.items()):
        n=len(points)
        if n<4:continue
        x=sum(r[0]for r in points)/n;y=sum(r[1]for r in points)/n
        mag=sum(math.hypot(*r)for r in points)/n
        # Scalar mean speed generally exceeds the speed of the mean vector.
        summary.append(dict(date=date,count=n,mean_east_ms=round(x,5),mean_north_ms=round(y,5),mean_speed_ms=round(mag,5)))
    return dict(lat=a['lat'],lon=a['lng'],depth_m=depth,snap_distance_m=distance,unit='m/s',
        columns=['time_utc','eastward_m_s','northward_m_s'],series=output,days=summary)

def thermocline(a,location,as_of):
    v=a['variables']['Thermocline']
    if a['resample']!='daily mean' or v['unit']!='m' or v['description']!='Thermocline depth':return
    if not water_polygon(location).is_valid:return
    history=[]
    for stamp,x in zip(a['time'],v['data'],strict=True):
        t=dt.datetime.fromisoformat(stamp)
        if t.utcoffset()!=dt.timedelta(0):raise ValueError('Timezone')
        if x is None or not 0<x<2000 or t.date()>=as_of:continue
        history.append([t.date().isoformat(),x])
    if not history:return
    assert [r[0]for r in history]==sorted(set(r[0]for r in history))
    return dict(series=history,columns=['date_utc','daily_mean_depth_m'],unit='m')

def run():
    issue=utc()
    links=json.loads((ROOT/'links.json').read_bytes())
    data={};totals=Counter();rejected=[]
    for path in sorted((ROOT/'modelled'/issue.strftime('%Y%m%d')).glob('*/*.json')):
        model=path.parent.name
        if model not in ('simstrat','delft3d-flow','mitgcm'):continue
        site=links[path.stem];i=site['id']
        b=path.read_bytes()
        when=dt.datetime.fromtimestamp(path.stat().st_mtime,dt.timezone.utc)
        if when.date()!=issue:continue
        values=(thermocline if model=='simstrat' else vectors)(json.loads(b),site,issue)
        if not values:rejected.append(path.stem+'/'+model);continue
        values.update(retrieved_at=when.isoformat(timespec='seconds'),sha256=hashlib.sha256(b).hexdigest(),model=model)
        kind='thermocline' if model=='simstrat'else 'current'
        totals[model]+=1;totals[kind+'_values']+=len(values['series'])
        data.setdefault(i,dict(location=site,models={} ))['models'][model]=values
    for kind in ('current','thermocline'):
        totals[kind+'_lakes']=sum(any((k=='simstrat')==(kind=='thermocline')for k in v['models']) for v in data.values())
    meta=dict(issued=str(issue),lakes=len(data),counts=totals,credit='Alplakes, Eawag (CC BY 4.0). AlgaDoc aggregated three-hourly model output by UTC date.',
         source=API+'/docs',license='https://creativecommons.org/licenses/by/4.0/',excluded=rejected,
         type='modelled',model_input=False,run_initialization_utc=None,
         scope='One grid cell for each velocity product. Simstrat provides lake-scale thermocline depths. No inlet, outlet or intake mapping.')
    if not data:
        if not (DATA/'AlgaDoc-flow-audit.json').exists():raise ValueError('No reviewed hydrodynamics')
        print('Retained previous dated hydrodynamic archive')
        return
    save('modelled-water',data)
    (DATA/'AlgaDoc-flow-audit.json').write_text(json.dumps(meta,indent=1))
    print(totals,rejected)
if __name__=='__main__':run()
