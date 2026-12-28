"""Forecast origins every seven days. Never infer a negative label from a cloudy week."""
import gzip,json,zipfile
import numpy as np
from .archive import DATA, CACHE, day, load
from .features import START,HORIZONS,NAMES,bounds,build

def held(lat,lon):
    # Disjoint 5 degree spatial blocks, selected independently of outcomes.
    import hashlib
    tile=f'{int((lat+90)//5)}:{int((lon+180)//5)}'
    return int(hashlib.sha256(tile.encode()).hexdigest()[:8],16)%5==0

def make():
    meta=json.loads((DATA/'AlgaDoc-lakes.json').read_text())
    blocks=[]
    with zipfile.ZipFile(DATA/'AlgaDoc-water.zip') as z:
        for k,i in enumerate(z.namelist()):
            a=load(z,i)
            if len(a)<60: continue
            for h in HORIZONS:
                times=np.arange(START,day('2023-01-01')-h-6,7)
                end=times+h+6
                eligible=((end<day('2020-01-01'))|((times>=day('2020-01-01'))&(end<day('2021-01-01')))|(times>=day('2021-01-01')))
                y,n=bounds(a,times,h)
                mask=eligible&(n>0)
                if not mask.any(): continue
                r=build(a,meta[i],times[mask],h)
                if r is None:continue
                X,ok,p80,_=r
                if not ok.any(): continue
                data=np.column_stack([np.full(len(X),int(i)),times[mask],np.full(len(X),h),np.full(len(X),held(*meta[i][:2])),n[mask],y[mask]>p80,X])[ok]
                blocks.append(data.astype('float32'))
            if k%500==0:print(k,len(blocks))
    m=np.concatenate(blocks)
    print(m.shape,len(set(m[:,0])),int(m[:,4].sum()))
    np.save(CACHE/'matrix.npy',m,allow_pickle=False)

if __name__=='__main__': make()
