"""Cache a limited subset of public numeric Alplakes products, with serial backoff.
No lake is selected by name alone. Source points need a unique HydroLAKES intersection.
"""
import datetime as dt, json, gzip, time, re, sys, hashlib, math, collections
from pathlib import Path
import requests
from .archive import CACHE
from .spatial import HYDRO,utc
ROOT=CACHE/'AlgaDoc-hydrodynamics'
GIT='https://raw.githubusercontent.com/eawag-surface-waters-research/alplakes-react/b91574c04b07f87b5257597fbbcfd27fc3148206/metadata/'
API='https://alplakes-api.eawag.ch'
S3='https://eawagrs.s3.eu-central-1.amazonaws.com/alplakes/metadata/'
HEADERS={'User-Agent':'AlgaDoc/1.0 (+https://algadoc.vercel.app/)'}
FEEDS=[('sentinel3','chla'),('sentinel3','Zsd_lee'),('sentinel3','tsm_binding754'),
       ('collection','ST'),('sentinel2','tsm_dogliotti665'),('sentinel2','Z490')]
def cached(name,url,pause=2,params=None,age=None):
    path=ROOT/name
    if path.exists() and (age is None or time.time()-path.stat().st_mtime<age):
        return json.loads(path.read_bytes())
    path.parent.mkdir(parents=True,exist_ok=True)
    time.sleep(pause)
    r=requests.get(url,timeout=(10,65),params=params,headers=HEADERS)
    if r.status_code==429:
        time.sleep(max(120,int(r.headers.get('Retry-After','120'))))
        raise RuntimeError('Rate limit. Stop and resume later.')
    r.raise_for_status()
    obj=r.json()
    if isinstance(obj,dict) and ('error'in obj or 'detail'in obj):raise ValueError('Upstream error')
    part=path.with_suffix('.part')
    part.write_bytes(r.content)
    part.replace(path)
    return obj

def metadata():
    for name,url in [('schema.json',API+'/openapi.json'),('satellite_metadata.json',GIT+'satellite_metadata.json')]:
        cached(name,url)
    return {m['key']:m for m in cached('metadata.json',GIT+'metadata.json') if re.fullmatch('[a-zA-Z0-9_-]+',m['key'])}

def geometry():
    from shapely.geometry import Point,Polygon,shape
    from shapely import make_valid
    meta=metadata()
    shapes={f['properties']['key']:make_valid(shape(f['geometry'])) for f in cached('lakes.geojson',GIT+'lakes.geojson')['features']}
    points={}
    for k,m in sorted(meta.items()):
        if not .1<=float(m['area'])<2000:continue
        shape0=shapes.get(k)
        p=Point(float(m['longitude']),float(m['latitude']))
        if shape0 is not None and not shape0.contains(p):p=shape0.representative_point()
        points[k]=[round(p.x,7),round(p.y,7)]
    links={};rejected=collections.Counter()
    for j in range(0,len(points),18):
        keys=list(points)[j:j+18]
        param=dict(f='json',geometryType='esriGeometryMultipoint',geometry=json.dumps(dict(points=[points[k]for k in keys]),separators=(',',':')),
                  inSR=4326,outSR=4326,geometryPrecision=6,spatialRel='esriSpatialRelIntersects',
                  outFields='Hylak_id,Lake_name,Country,Lake_area',returnGeometry='true')
        tag=hashlib.sha256(json.dumps(param,sort_keys=True).encode()).hexdigest()[:16]
        resp=cached('coast/'+tag+'.json',HYDRO,1.5,param)
        if resp.get('exceededTransferLimit'):raise ValueError('HydroLAKES response truncated')
        features=[]
        for f in resp['features']:
            poly=Polygon()
            for r in f['geometry']['rings']:poly=poly.symmetric_difference(make_valid(Polygon(r)))
            features.append((f['attributes'],poly))
        for k in keys:
            pt=Point(points[k])
            valid=[(attr,poly)for attr,poly in features if poly.contains(pt)]
            if len(valid)!=1:rejected['point']+=1;continue
            a,poly=valid[0];m=meta[k]
            footprint=shapes.get(k)
            overlap=None
            if footprint is not None:
                same=poly.intersection(footprint).area
                overlap=[same/poly.area,same/footprint.area]
                if min(overlap)<.75:rejected['polygon']+=1;continue
            ratio=float(a['Lake_area'])/float(m['area'])
            if not .8<=ratio<=1.25:rejected['area']+=1;continue
            if poly.boundary.distance(pt)<.0003:rejected['shore']+=1;continue
            links[k]=dict(id=str(a['Hylak_id']),key=k,name=m['name']['EN'],country=a['Country'],
                hydro_name=a['Lake_name'],area_km2=a['Lake_area'],area_ratio=ratio,overlap=overlap,
                lon=pt.x,lat=pt.y,polygon=tag)
        print('checked',len(keys)+j,len(links),rejected)
    freq=collections.Counter(v['id']for v in links.values())
    unique={k:r for k,r in links.items()if freq[r['id']]==1}
    (ROOT/'links.json').write_text(json.dumps(unique,ensure_ascii=False,indent=1))
    print('accepted',len(unique))

def products():
    meta=metadata()
    files=cached('remotesensing.json',API+'/remotesensing/metadata',age=86400)
    failures=0
    for satellite,variable in FEEDS:
        done=0
        if (ROOT/'links.json').exists():links=json.loads((ROOT/'links.json').read_bytes())
        else:links=meta
        targets=[k for k in links if variable in files.get(k,{}).get(satellite,[])]
        for k in sorted(targets,key=lambda k:-float(meta[k]['area'])):
            name=f'{satellite}/{k}/{variable}.json'
            try:
                a=cached('scenes/'+name,S3+name,pause=1.85,age=86400)
                assert type(a)==list and (not a or set(['dt','k','p','vp','mean'])<=set(a[0]))
                done+=1
                if done%20==0:print(variable,done,len(targets),int(time.time()))
            except (requests.RequestException,ValueError,AssertionError)as exc:
                print('skip',name,type(exc).__name__);failures+=1
                if failures>=20:return
        print('finished',variable,done,len(targets))

def hydrodynamics():
    links=json.loads((ROOT/'links.json').read_bytes())
    run_day=utc()
    now=run_day.strftime('%Y%m%d')
    models=cached('simulations.json',API+'/simulations/metadata',age=86400)
    def job(name,path,params):
        try:
            data=cached(name,API+path,pause=5,params=params)
            print(name,len(data['time']),data['time'][0],data['time'][-1])
        except (requests.RequestException,KeyError,ValueError,IndexError)as exc:
            print('skip',name,type(exc).__name__)
    for a in models:
        key=a['model']
        if key not in ('delft3d-flow','mitgcm'):continue
        for r in a['lakes']:
            k=r['name']
            if k not in links:continue
            m=links[k]
            start=run_day-dt.timedelta(days=7)
            end=min(run_day+dt.timedelta(days=3),dt.date.fromisoformat(r['end_date'][:10]))
            if end<run_day:continue
            path='/simulations/point/'+key+'/'+k+'/'+start.strftime('%Y%m%d0000')+'/'+end.strftime('%Y%m%d2300')+'/1/'+str(m['lat'])+'/'+str(m['lon'])
            job(f'modelled/{now}/{key}/{k}.json',path,dict(variables='velocity'))
    for a in cached('simulations-1d.json',API+'/simulations/1d/metadata',age=86400):
        if a['model']!='simstrat':continue
        for r in a['lakes']:
            k=r['name']
            if k not in links or 'Thermocline'not in r['variables']:continue
            start=max(dt.date.fromisoformat(r['start_date'][:10]),dt.date(2023,1,1))
            end=min(run_day-dt.timedelta(days=1),dt.date.fromisoformat(r['end_date'][:10]))
            if end<start:continue
            path='/simulations/1d/point/simstrat/'+k+'/'+start.strftime('%Y%m%d0000')+'/'+end.strftime('%Y%m%d2300')+'/1'
            job(f'modelled/{now}/simstrat/{k}.json',path,dict(resample='daily',variables='Thermocline'))
if __name__=='__main__':
    ROOT.mkdir(parents=True,exist_ok=True)
    {'geometry':geometry,'products':products,'hydrodynamics':hydrodynamics}[sys.argv[1]]()
