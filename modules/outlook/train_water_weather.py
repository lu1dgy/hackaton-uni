"""Predict median lake temperature, turbidity and chlorophyll-a using lagged meteorology.
Fit on 2017–2020, use 2021 development residuals for a marginal interval.
Require improvements against rolling seasonality AND same-sample control.
"""
from .water_weather import PROPERTIES,INPUTS,regressors,amount
from .archive import DATA,CACHE,load,day
from .forecast import archive
from .features import NAMES,bounds
from .anomalies import contrasts,TERMS
from .power import station
from sklearn.linear_model import Ridge
import io
import numpy as np,zipfile,json

def samples():
    m=np.load(CACHE/'matrix.npy',mmap_mode='r')
    groups={str(int(a[0,0])):a for a in np.split(m,np.flatnonzero(np.diff(m[:,0]))+1)}
    parts=[]
    with zipfile.ZipFile(DATA/'AlgaDoc-POWER.zip')as z:
        for path in z.namelist():
            i=path.split('.')[0]
            if i not in groups:continue
            a=groups[i]
            meta,v=station(io.BytesIO(z.read(path)))
            wx=contrasts(v,day(meta['start']),a[:,1])
            u=load(archive(),i)
            # Weekly leads vary by row. bounds accepts per-row integer offsets.
            values=[]
            for name,(col,_)in PROPERTIES.items():
                y,n=bounds(u[:,[0,col]],a[:,1].astype(int),a[:,2].astype(int))
                assert (n==a[:,4]).all()
                values.append(y)
            b=np.column_stack([a[:,:5],np.asarray(values).T,a[:,[6+NAMES.index(k)for k in INPUTS]],wx])
            parts.append(b[np.isfinite(b).all(axis=1)])
    return np.concatenate(parts)

def summary(y,v,b,c,i,q):
    e=np.abs(y-v)
    g=np.abs(y-b)
    z=np.abs(y-c)
    ids,idx=np.unique(i,return_inverse=True)
    diff=np.bincount(idx,weights=z-e)/np.bincount(idx)
    boot=np.random.default_rng(36).choice(diff,(1000,len(ids))).mean(axis=1)
    return dict(n=len(e),lakes=len(ids),mae=float(e.mean()),rmse=float(np.sqrt((e**2).mean())),
        seasonal_mae=float(g.mean()),control_mae=float(z.mean()),coverage80=float((e<=q).mean()),
        lake_gain_ci95=np.percentile(boot,[2.5,97.5]).tolist(),bias=float((v-y).mean()))

def estimate(m,h,key,j):
    a=m[m[:,2]==h]
    i,t,_,held,n=a[:,:5].T
    y=a[:,5+j]
    f=dict(zip(INPUTS,a[:,8:8+len(INPUTS)].T))
    x,b=regressors(f,a[:,8+len(INPUTS):],key)
    z=y-b if key=='temperature' else np.log((y+.1)/(b+.1))
    fit=(held==0)&(t+h+6<day('2021-01-01'))
    dev=(held==0)&(t>=day('2021-01-01'))&(t+h+6<day('2022-01-01'))
    test=(t>=day('2022-01-01'))
    geo=test&(held==1)
    def ridge(X):
        return Ridge(alpha=120,fit_intercept=False).fit(X[fit],z[fit]).coef_
    w=ridge(x)
    ctrl=amount(key,b,x[:,:8]@ridge(x[:,:8]))
    out=amount(key,b,x@w)
    q=float(np.quantile(np.abs(out[dev]-y[dev]),.8,method='higher'))
    report=dict(train=int(fit.sum()),train_lakes=len(set(i[fit])),weights=w.tolist(),terms=TERMS,q80=q)
    for name,k in [('development',dev),('test',test),('geographic',geo),('two_days',geo&(n>=2)),('kinneret',test&(i==1414))]:
        if k.any():report[name]=summary(y[k],out[k],b[k],ctrl[k],i[k],q)
    report['enabled']=all(k in report and report[k]['lakes']>=20 and report[k]['mae']<min(report[k]['seasonal_mae'],report[k]['control_mae']) for k in ['development','test','geographic']) and report['test']['lake_gain_ci95'][0]>0
    print(key,h,report['enabled'],[(s,*[round(report[s][k],4)for k in ['mae','control_mae','seasonal_mae','coverage80']]) for s in ('development','test','geographic') if s in report])
    return report

def run():
    data=samples()
    report={key+str(h):estimate(data,h,key,j)for h in (14,30) for j,key in enumerate(PROPERTIES)}
    (DATA/'AlgaDoc-water-weather.json').write_text(json.dumps(report,indent=1,allow_nan=False))
if __name__=='__main__':run()
