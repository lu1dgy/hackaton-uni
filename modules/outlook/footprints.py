"""Validated, fixed interior sampling points for local satellite retrievals."""
import math,json,time,gzip
import numpy as np
from .spatial import get,HYDRO
from .sources import DATA,CACHE
from .forecast import read

def build_samples(rings):
    import shapely
    from shapely.geometry import Polygon
    polys=[]
    for r in rings:
        if len(r)<4:continue
        p=Polygon(r)
        if p.is_empty:continue
        if not p.is_valid:p=p.buffer(0)
        if not p.is_empty:polys.append(p)
    outer=max(polys,key=lambda p:p.area)
    bounds=np.asarray([p.bounds for p in polys])
    w,s=np.min(bounds[:,:2],axis=0)
    e,n=np.max(bounds[:,2:],axis=0)
    if e-w>85 or not outer.area: return []
    scale=max(.1,math.cos((s+n)*math.pi/360))
    step=max(.0028,math.sqrt(outer.area*scale/250),math.sqrt((e-w)*(n-s)*scale/5000))
    x,y=np.meshgrid(np.arange(w+step/scale/2,e,step/scale),np.arange(s+step/2,n,step))
    x=x.flatten()
    y=y.flatten()
    for p in polys:shapely.prepare(p)
    def mask(x,y):
        a=np.zeros(x.shape,bool)
        for p,(x0,y0,x1,y1) in zip(polys,bounds):
            k=(x>=x0)&(x<=x1)&(y>=y0)&(y<=y1)
            if k.any():a[k]^=shapely.contains_xy(p,x[k],y[k])
        return a
    sel=mask(x,y)
    x,y=x[sel],y[sel]
    out=[]
    for m in (.005,.0025):
        valid=np.ones(len(x),bool)
        for dx,dy in [(-1,-1),(1,1),(-1,1),(1,-1)]:
            valid&=mask(x+m*dx/scale,y+m*dy)
        points=np.stack([x[valid],y[valid]],axis=1)
        if len(points)>160:points=points[np.linspace(0,len(points)-1,num=160).astype(int)]
        out.append(points.round(5).tolist())
    return out
def pull():
    dest=CACHE/'shore'
    dest.mkdir(exist_ok=True)
    ids=sorted(read('lakes'),key=lambda i:(i not in {'1414','1261','1282','78','9','11','16','792','6'},-read('lakes')[i][5]))
    point_file=CACHE/'interior.json'
    points=json.loads(point_file.read_text()) if point_file.exists() else {}
    ids=[i for i in ids if i not in points]
    for j in range(0,len(ids),32):
        group=ids[j:j+32]
        key=dest/('_'.join(group[:2])+'.json.gz')
        try:
            if not key.is_file():
                res=get(HYDRO,where='Hylak_id IN ('+','.join(group)+')',f='json',outSR=4326,outFields='Hylak_id',geometryPrecision=5,maxAllowableOffset=.00125,returnGeometry='true')
                assert 'features' in res
                key.write_bytes(gzip.compress(json.dumps(res,separators=(',',':')).encode()))
                time.sleep(.5)
            else:res=json.loads(gzip.decompress(key.read_bytes()))
            for r in res['features']:
                i=str(r['attributes']['Hylak_id'])
                if i in group:
                    try: points[i]=build_samples(r['geometry']['rings'])
                    except Exception as e:print('skip',i,type(e).__name__)
            if j==0 or j%160==0 or j+32>=len(ids):
                tmp=point_file.with_suffix('.tmp')
                tmp.write_text(json.dumps(points,separators=(',',':')))
                tmp.replace(point_file)
                print(len(points),sum(bool(v and v[0]) for v in points.values()))
        except Exception as e:print(group[0],type(e).__name__)
    (DATA/'AlgaDoc-interior.json.gz').write_bytes(gzip.compress(point_file.read_bytes(),mtime=0))
if __name__=='__main__':pull()
