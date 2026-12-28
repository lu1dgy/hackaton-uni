"""Coarse polygon sampling of public COGs, never silently substituting a point for a lake."""
import datetime as dt
import math,json,concurrent.futures as cf, warnings
from functools import lru_cache
import numpy as np
import requests
from urllib.parse import urlparse
from .sources import CACHE, DATA

HYDRO='https://services5.arcgis.com/caWDr9qv9f34KIAZ/arcgis/rest/services/HydroLAKES_Polygons/FeatureServer/0/query'
LAND='https://planetarycomputer.microsoft.com/api/stac/v1/search'
S2='https://earth-search.aws.element84.com/v1/search'
POINTS={1414:(32.82,35.59),9:(42.1,-81.2),16:(-1.1,33),78:(-15.8,-69.4),11:(53.4,107.7)}
def utc():
    return dt.datetime.now(dt.timezone.utc).date()
def get(url,**params):
    res=requests.get(url,params=params,timeout=(7,40))
    res.raise_for_status()
    return res.json()

def lake(lat=None,lon=None,i=None):
    fields='Hylak_id,Lake_name,Country,Lake_area,Depth_avg'
    params={'where':f'Hylak_id={int(i)}'} if i else dict(geometry=f'{lon},{lat}',geometryType='esriGeometryPoint',spatialRel='esriSpatialRelIntersects',inSR=4326)
    obj=get(HYDRO,f='json',outSR=4326,geometryPrecision=5,outFields=fields,returnGeometry='true',**params)
    if 'error' in obj:raise ValueError('HydroLAKES unavailable')
    if len(obj.get('features',[]))!=1:raise LookupError('No unique HydroLAKES polygon')
    return obj['features'][0]

def grid(feature):
    from rasterio import features,transform
    rings=feature['geometry']['rings']
    points=np.array([p[:2] for ring in rings for p in ring])
    west,south=points.min(axis=0)
    east,north=points.max(axis=0)
    if east-west>180: raise ValueError('Dateline crossing')
    cos=math.cos(math.radians((south+north)/2))
    scale=max((north-south)/200,(east-west)*cos/200,20/111320)
    h,w=max(1,round((north-south)/scale)),max(1,round((east-west)*cos/scale))
    tr=transform.from_bounds(west,south,east,north,w,h)
    # Polygon rings use the even-odd fill rule, including islands and multipart lakes.
    mask=np.zeros((h,w),bool)
    for ring in rings:
        if len(ring)>=4:
            mask ^= features.geometry_mask([dict(type='Polygon',coordinates=[ring])],mask.shape,tr,invert=True)
    if mask.sum()<25:raise ValueError('Insufficient lake cells')
    iy,ix=np.nonzero(mask)
    xs=west+(ix+.5)*tr.a
    ys=north+(iy+.5)*tr.e
    weights=np.cos(np.deg2rad(ys))
    return dict(bounds=[west,south,east,north],mask=mask,xs=xs,ys=ys,weights=weights/weights.sum(),area=feature['attributes']['Lake_area'])

def band(asset,g,token):
    import rasterio as rio
    from rasterio import warp,windows
    path=asset['href']
    u=urlparse(path)
    host='landsateuwest.blob.core.windows.net' if token else 'e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com'
    if u.scheme!='https' or u.hostname!=host or (token and not u.path.startswith('/landsat-c2/')):
        raise ValueError('Invalid asset origin')
    if token: path+='?'+token
    with rio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',GDAL_HTTP_TIMEOUT='25',GDAL_HTTP_CONNECTTIMEOUT='6',
                 GDAL_HTTP_MAX_RETRY='1',GDAL_HTTP_RETRY_DELAY='1',CPL_VSIL_CURL_USE_HEAD='YES'):
        with rio.open(path) as f:
            x,y=warp.transform('EPSG:4326',f.crs,g['xs'].tolist(),g['ys'].tolist())
            col,row=(~f.transform)*(np.asarray(x),np.asarray(y))
            ok=(col>=0)&(row>=0)&(col<f.width)&(row<f.height)
            out=np.zeros(len(col))
            if not ok.any(): return out
            x0,y0=int(col[ok].min()),int(row[ok].min())
            width,height=int(col[ok].max())+1-x0,int(row[ok].max())+1-y0
            window=windows.Window(x0,y0,width,height)
            w,h=min(width,560),min(height,560)
            a=f.read(1,window=window,out_shape=(h,w),resampling=rio.enums.Resampling.nearest)
            out[ok]=a[((row[ok]-y0)*h/height).astype(int),((col[ok]-x0)*w/width).astype(int)]
            return out

def tile(item,g,token):
    keys=['qa_pixel','qa','lwir11'] if token else ['scl','red','rededge1','green']
    with cf.ThreadPoolExecutor(len(keys)) as pool:
        a,b,c,*rest=pool.map(lambda k:band(item['assets'][k],g,token),keys)
    if token:
        flags=a.astype(int)
        temp=c*.00341802+149-273.15
        valid=((flags&63)==0)&((flags&128)>0)&(b>0)&(b<=200)&(temp>=-2)&(temp<=45)
        return np.where(valid,temp,np.nan),np.where(valid,b/100,np.nan)
    vals=[]
    for raw,key in zip([b,c,*rest],keys[1:]):
        meta=item['assets'][key]['raster:bands'][0]
        vals.append(raw*meta['scale']+meta.get('offset',0))
    red,edge,green=vals
    valid=(a==6)&(red>0)&(edge>0)&(green>0)&(np.maximum.reduce(vals)<.4)
    return (np.where(valid,(edge-red)/np.maximum(.0001,edge+red),np.nan),
            np.where(valid,(red-green)/np.maximum(.0001,red+green),np.nan))

def catalogue(g,thermal,period=None):
    params=dict(collections='landsat-c2-l2' if thermal else 'sentinel-2-c1-l2a',bbox=','.join(map(str,g['bounds'])),limit=100)
    if period:params['datetime']=period
    items=get(LAND if thermal else S2,**params)['features']
    groups={}
    for a in items:
        if thermal and ('_L2SP_' not in a['id'] or not a['id'].startswith(('LC08','LC09'))):continue
        if a['properties'].get('eo:cloud_cover',0)>85:continue
        west,south,east,north=a['bbox']
        area=g['weights'][(g['xs']>=west)&(g['xs']<=east)&(g['ys']>=south)&(g['ys']<=north)].sum()
        if area<.01:continue
        groups.setdefault(a['properties']['datetime'][:10],[]).append((float(area),a))
    return [(date,[a for _,a in sorted(v,key=lambda z:-z[0])[:6]]) for date,v in sorted(groups.items(),reverse=True)]

def capture(g,thermal=False,period=None,need=5):
    token=get('https://planetarycomputer.microsoft.com/api/sas/v1/token/landsateuwest/landsat-c2')['token'] if thermal else None
    frames=[]
    failed=0
    for date,items in catalogue(g,thermal,period)[:need+4]:
        values=np.full(len(g['weights']),np.nan)
        aux=values.copy()
        sources=[]
        for item in items:
            try: x,b=tile(item,g,token)
            except Exception:
                failed+=1
                continue
            mask=np.isnan(values)&np.isfinite(x)
            if mask.any():
                values[mask],aux[mask]=x[mask],b[mask]
                sources.append(item['id'])
            if g['weights'][np.isfinite(values)].sum()>.9:break
        cover=g['weights'][np.isfinite(values)].sum()
        if cover>=.1 and np.isfinite(values).sum()>=20:
            frames.append((date,values,aux,float(cover),sources))
        if len(frames)>=need:break
    return frames,failed

def reduce_frames(g,frames,temps,old=()):
    def stat(a):
        return [round(float(x),5) for x in np.nanpercentile(a,[10,50,90])]
    def summary(frame):
        date,x,aux,c,s=frame
        return dict(date=date,cells=int(np.isfinite(x).sum()),p10_p50_p90=stat(x),sd=round(float(np.nanstd(x)),5),aux_median=stat(aux)[1],coverage=round(c,4),scenes=s)
    result=dict(sensor='Sentinel-2 L2A',grid=list(g['mask'].shape),area_km2=g['area'],
                optical=list(map(summary,frames)),thermal=list(map(summary,temps)),seasonal=list(map(summary,old)))
    if len(frames)<2:return result
    date,a,_,_,_=frames[0]
    prev=frames[1]
    paired=np.isfinite(a)&np.isfinite(prev[1])
    lag=(dt.date.fromisoformat(date)-dt.date.fromisoformat(prev[0])).days
    if paired.sum()>=20 and g['weights'][paired].sum()>=.1 and 0<lag<=45:
        result['change_per_day']=round(float(np.median(a[paired]-prev[1][paired]))/lag,6)
        result['change_days']=lag
    def compare(history,min_n,kind):
        if len(history)<min_n:return
        values=np.array([f[1] for f in history])
        valid=np.isfinite(a)&(np.isfinite(values).sum(axis=0)>=min_n)
        if valid.sum()<20:return
        diff=np.zeros_like(a)
        diff[valid]=a[valid]-np.nanmedian(values[:,valid],axis=0)
        w=g['weights']
        c=float(w[valid].sum())
        if c<.1:return
        hot=valid&(diff>=.05)
        p=float(w[hot].sum())
        entry=dict(n=int(valid.sum()),delta_median=round(float(np.median(diff[valid])),5),threshold=.05,coverage=round(c,5),
                fraction=round(p/c,5),anomaly_km2=round(p*g['area'],3),whole_lake_bounds=[round(p,5),round(min(1,1-c+p),5)],
                sensitivity={str(t):round(float(w[valid&(diff>=t)].sum())/c,5) for t in [.03,.05,.1]})
        if kind=='recent':
            grid=np.zeros(g['mask'].shape,np.uint8)
            grid[g['mask']]=np.where(hot,3,np.where(valid,2,1))
            entry['map']=''.join(map(str,grid.flatten().tolist()))
        result[kind]=entry
    compare([f for f in frames[1:] if (dt.date.fromisoformat(date)-dt.date.fromisoformat(f[0])).days<=45],2,'recent')
    # Compare year medians so a single well-observed year cannot be counted twice.
    yearly=[]
    current=dt.date.fromisoformat(date)
    for offset in (1,2,3):
        try:anchor=current.replace(year=current.year-offset)
        except ValueError:anchor=current.replace(year=current.year-offset,day=28)
        # A January scene may be part of the preceding December's window.
        matches={f[0]:f[1] for f in old if abs((dt.date.fromisoformat(f[0])-anchor).days)<=30}
        if not matches:continue
        values=np.array(list(matches.values()))
        with warnings.catch_warnings():
            warnings.simplefilter('ignore',category=RuntimeWarning)
            yearly.append((str(anchor),np.nanmedian(values,axis=0)))
    compare(yearly,2,'season')
    return result

def run(feature,with_season=True):
    g=grid(feature)
    failures={}
    def collect(key,**kw):
        try:
            rows,errors=capture(g,**kw)
            if errors: failures[key]=errors
            return rows
        except Exception as e:
            failures[key]=type(e).__name__
            return []
    with cf.ThreadPoolExecutor(2) as p:
        job=p.submit(collect,'landsat',thermal=True,need=1)
        frames=collect('sentinel',need=5)
        temps=job.result()
    old=[]
    if with_season and frames:
        d=dt.date.fromisoformat(frames[0][0])
        for j in (1,2,3):
            center=d-dt.timedelta(days=round(j*365.2425))
            period=f'{center-dt.timedelta(days=16)}T00:00:00Z/{center+dt.timedelta(days=16)}T23:59:59Z'
            old+=collect('year'+str(j),period=period,need=2)
    return dict(**reduce_frames(g,frames,temps,old),failures=failures,retrieved=utc().isoformat())

def frame_file(i,key):
    p=CACHE/f'frame{i}_{key}'
    if not p.exists(): return []
    return [(d,np.array(x),np.array(b),c,s) for d,x,b,c,s in json.loads(p.read_text())]

def from_cache(i):
    f=json.loads((CACHE/f'p{i}').read_text())
    g=grid(f)
    old=[r for y in range(2023,2026) for r in frame_file(i,y)]
    mtime=max(p.stat().st_mtime for p in CACHE.glob(f'frame{i}_*'))
    return dict(**reduce_frames(g,frame_file(i,'s2'),frame_file(i,'ls'),old),
                retrieved=dt.datetime.fromtimestamp(mtime,dt.timezone.utc).date().isoformat())

if __name__=='__main__':
    for i in (1414,78,9):
        if not (CACHE/f'frame{i}_s2').exists():continue
        r=from_cache(i)
        (DATA/f'AlgaDoc-spatial-{i}.json').write_text(json.dumps(r,separators=(',',':')))
        print(i,r.get('change_per_day'),{k:v for k,v in r.get('recent',{}).items() if k!='map'},r.get('season'))
