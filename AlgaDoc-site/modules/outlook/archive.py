"""Index the daily Lakes_cci archive for fast read-only queries by exact HydroLAKES ID."""
import io, zipfile, json, gzip, datetime as dt
import numpy as np
from .sources import DATA,CACHE,prepare,sites

EPOCH=dt.date(2000,1,1)
def day(s):
    return (dt.date.fromisoformat(s)-EPOCH).days
def iso(d):
    return (EPOCH + dt.timedelta(days=int(d))).isoformat()

def build():
    prepare()
    meta=sites()
    n=ok=0
    with zipfile.ZipFile(CACHE/'hylak_id.zip') as z, zipfile.ZipFile(DATA/'AlgaDoc-water.zip','w',compression=zipfile.ZIP_DEFLATED,compresslevel=5) as out:
        index={}
        for i,(lat,lon,country,count,climate) in meta.items():
            with z.open(f'{i}.csv') as f:
                raw=np.loadtxt(f,delimiter=',',skiprows=1,dtype=np.float32,converters={0:day},ndmin=2,encoding='ascii')
            assert len(raw)==count and np.all(np.diff(raw[:,0])>0)
            n+=len(raw)
            # Native flags 2 and 3 use full-series statistics. Never use these to filter for modelling.
            good=(np.min(raw[:,[6,13,20]],axis=1)>=10)&(np.min(raw[:,[5,12,19]],axis=1)>=3)&np.all(np.isfinite(raw),axis=1)
            x=raw[good][:,[0,3,10,17,4,11,18,6,13,20]]
            ok+=len(x)
            index[i]=[lat,lon,country,count,climate,len(x),iso(raw[0,0]),iso(raw[-1,0])]
            if len(x):
                # Input archive reports tenths and integral days/coverage. Compress column-wise.
                buf=np.rint(x.T*10)
                assert np.allclose(buf.T/10,x,atol=.0001)
                out.writestr(str(i),buf.astype('<i4').tobytes())
            if len(index)%1000==0: print(len(index),n,ok)
    print(n,ok,len(index),sum(r[5]>0 for r in index.values()))
    (DATA/'AlgaDoc-lakes.json').write_text(json.dumps(index,ensure_ascii=False,separators=(',',':')))

def load(z,i):
    if str(i) not in z.NameToInfo: return np.empty((0,10),dtype=np.float64)
    return np.frombuffer(z.read(str(i)),dtype='<i4').reshape(10,-1).T/10.

if __name__=='__main__':build()
