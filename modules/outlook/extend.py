"""Supplement the HydroLAKES index with independently verified GLCD identifiers."""
import json,gzip,time,sys
import numpy as np
from .forecast import read
from .footprints import build_samples,DATA,CACHE,HYDRO,get
from .field import save

def run(through=2000):
    base=read('lakes')
    path=CACHE/'extra-geometry.json'
    sites=json.loads(path.read_text()) if path.exists() else {}
    ids=[str(i) for i in range(201,through+1) if str(i) not in sites and str(i) not in base]
    ids.sort(key=lambda i:(not(CACHE/f'modis/{i}.npz').exists(),int(i)))
    for j in range(0,len(ids),25):
        group=ids[j:j+25]
        try:
            r=get(HYDRO,where='Hylak_id IN ('+','.join(group)+')',f='json',outSR=4326,
                  outFields='Hylak_id,Lake_name,Country,Lake_area,Depth_avg',geometryPrecision=5,maxAllowableOffset=.00125,returnGeometry='true')
            assert 'features'in r
            (CACHE/'shore'/('glcd-'+group[0]+'.json.gz')).write_bytes(gzip.compress(json.dumps(r,separators=(',',':')).encode()))
            for row in r['features']:
                info=row['attributes']
                i=str(info['Hylak_id'])
                if i not in group:continue
                try:
                    pts=build_samples(row['geometry']['rings'])
                    if not pts or not pts[-1]:continue
                    x,y=min(pts[-1],key=lambda pt:sum((np.mean(pts[-1],axis=0)-pt)**2))
                    sites[i]=dict(meta=[y,x,info['Country']],name=[info[k]for k in ('Lake_name','Country','Lake_area','Depth_avg')],points=pts)
                except Exception as e:print('skip',i,type(e).__name__)
            print('geometry',len(sites))
            temp=path.with_suffix('.tmp')
            temp.write_text(json.dumps(sites,ensure_ascii=False,separators=(',',':')))
            temp.replace(path)
            time.sleep(1.8)
        except Exception as e:print(type(e).__name__);time.sleep(7)

def export(eligible):
    path=CACHE/'extra-geometry.json'
    sites=json.loads(path.read_text()) if path.exists() else {}
    ext={i:s for i,s in sites.items() if i in eligible}
    old=json.loads((CACHE/'interior.json').read_text())
    save('interior',{**old,**{i:s['points']for i,s in ext.items()}})
    # A verified HydroLAKES link identifies the aggregated NetCDF. Never treat
    # a station location as a MODIS pixel or change the station refresh grid.
    fields=read('field-index')
    optical=read('optical-sites')
    for key in sorted(set(eligible)-set(ext)-set(read('lakes')),key=int):
        if int(key)<=2000:continue
        if key in optical:
            name,country,y,x=optical[key]
            kind='optical polygon'
        elif key in fields:
            info=fields[key]
            x,y,name,country=info['x'],info['y'],info['name'],info['country']
            kind='station location'
        else:continue
        if not (-180<=x<=180 and -90<=y<=90):
            raise ValueError(f'Invalid map coordinates for HydroLAKES {key}')
        # Some linked stations have no verified lake name. Match the catalogue
        # fallback, without promoting a sampling station name to a lake name.
        name=(name or '').strip() or 'Lake '+key
        ext[key]=dict(meta=[y,x,country],name=[name,country,None,None],position_kind=kind)
    save('more-lakes',{i:[*s['meta'],*s['name']]for i,s in ext.items()})
    return ext
if __name__=='__main__':run()
