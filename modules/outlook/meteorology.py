"""Test an additive update of historical log odds, preserving the strong seasonal benchmark."""
import io
import numpy as np,math,datetime as dt,json
from scipy.optimize import minimize
from scipy.special import expit
from .anomalies import contrasts,probability,TERMS
from .archive import day,iso,DATA,CACHE
from .power import station
from .train import metrics
from .features import NAMES
from .modelfeatures import NAMES as MOD_NAMES
from .field import save
from .spatial import utc

def offset(X,base,y):
    logit=np.log(np.clip(base,.01,.99)/np.clip(1-base,.01,.99))
    def fun(w):
        z=logit+X@w
        return (np.logaddexp(0,z)-y*z).sum()+50*w@w,X.T@(expit(z)-y)+100*w
    res=minimize(fun,np.zeros(X.shape[1]),jac=True,method='L-BFGS-B')
    if not res.success:raise ValueError('Weather update did not converge')
    return res.x

def prepare():
    # Use only coordinates present when the last data bundle was built.
    import zipfile
    groups={}
    for name,mfile in [('cci','matrix'),('glcd','modstudy')]:
        m=np.load(CACHE/(mfile+'.npy'),mmap_mode='r')
        groups[name]={str(int(a[0,0])):a for a in np.split(m,np.flatnonzero(np.diff(m[:,0]))+1)}
    result={'cci':[],'glcd':[]}
    current={}
    with zipfile.ZipFile(DATA/'AlgaDoc-POWER.zip')as z:
        for key in z.namelist():
            i=key.split('.')[0]
            if not any(i in g for g in groups.values()):continue
            s,v=station(io.BytesIO(z.read(key)))
            start=day(s['start'])
            when=day(str(utc()))
            dates=np.arange(when,when+5)
            x=contrasts(v,start,dates)
            recent={iso(d):r.round(5).tolist() for d,r in zip(dates,x) if np.isfinite(r).all()}
            if recent:current[i]=recent
            for name,g in groups.items():
                if i not in g:continue
                m=g[i]
                idx=6+(NAMES.index('recent_season_rate') if name=='cci' else MOD_NAMES.index('recent_season_p'))
                x=contrasts(v,start,m[:,1])
                good=np.isfinite(x).all(axis=1)
                if good.any():result[name].append(np.column_stack([m[:,:6],m[:,idx],x])[good])
    save('power-anomalies',current)
    return result

def fit(data,h,name):
    a=data[data[:,2]==h]
    ids,when,_,hold,n,y,p=a[:,:7].T
    year=2021 if name=='cci' else 2023
    k0,k1=day(f'{year}-01-01'),day(f'{year+1}-01-01')
    # Final training year has no overlapping labels with the year of validation.
    fit=(when+h+6<k0)&(hold==0)
    dev=(when>=k0)&(when+h+6<k1)&(hold==0)
    test=(when>=k1)
    geo=(hold==1)&(when>=k0)
    X=a[:,7:]
    if len(set(ids[fit]))<20:return dict(enabled=False)
    w=offset(X[fit],p[fit],y[fit])
    pred=expit(np.log(np.clip(p,.01,.99)/np.clip(1-p,.01,.99))+X@w)
    assert abs(probability(p[25],X[25],w)-pred[25])<1e-6
    out=dict(train=int(fit.sum()),train_lakes=len(set(ids[fit])),terms=TERMS,weights=w.tolist(),year=year)
    for key,idx in [('development',dev),('test',test),('geographic',geo),('stricter',test&(n>=2)),('kinneret',test&(ids==1414))]:
        if idx.any():out[key]=metrics(y[idx],pred[idx],p[idx],ids[idx])
    keys=['development','test','geographic']
    out['enabled']=all(key in out and out[key]['lakes']>=20 and (out[key]['skill']or 0)>0 for key in keys)
    print(name,h,len(a),len(set(ids)),out['enabled'],[(key,round(out[key]['skill'],5),np.round(out[key]['lake_ci95'],5))for key in keys if key in out])
    return out

def run():
    models={}
    for name,pieces in prepare().items():
        if not pieces:continue
        m=np.concatenate(pieces)
        for h in (14,30):models[name+str(h)]=fit(m,h,name)
    (DATA/'AlgaDoc-anomalies.json').write_text(json.dumps(models,indent=1,allow_nan=False))
if __name__=='__main__':run()
