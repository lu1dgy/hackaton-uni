"""Time and geographic tests for descriptive cross-product estimates."""
import numpy as np
from scipy.stats import spearmanr
from .archive import DATA,load,day
from .forecast import read,archive
from .fresh import olci
from .prepare import held
from .align import features,climatology
import json

def collect():
    rows=[]
    for i,b in olci()[0].items():
        if i not in read('lakes'):continue
        a=load(archive(),i)
        if len(a)<60:continue
        d,u,v=np.intersect1d(a[:,0],b[:,0],return_indices=True)
        for t,j,k in zip(d,u,v):
            z=b[k]
            if z[1]<.25*z[2] or not .01<=z[3]<=300:continue
            season=climatology(a,t,t)
            if season is None:continue
            rows.append([int(i),t,held(*read('lakes')[i][:2]),a[j,1],a[j,3],season[0],season[2],*features(z,season)])
    return np.array(rows)

def train():
    a=collect()
    ids,t,h=a[:,:3].T
    fit=(t<day('2021-01-01'))&(h==0)
    dev=(t>=day('2021-01-01'))&(t<day('2022-01-01'))&(h==0)
    test=t>=day('2022-01-01')
    geo=(h==1)&(t>=day('2021-01-01'))
    results={}
    for j,name in enumerate(('chlorophyll','turbidity')):
        y=a[:,3+j]
        prior=a[:,5+j]
        target=np.log(y+.1)
        def regress(f):
            x=f[fit]
            w=np.linalg.solve(x.T@x+np.eye(f.shape[1])*5,x.T@target[fit])
            return w,np.maximum(0,np.exp(np.clip(f@w,-4,7))-.1)
        w,v=regress(a[:,7:])
        _,c=regress(a[:,7:11])
        gap=np.abs(target-np.log(v+.1))
        q=float(np.quantile(gap[dev],.8,method='higher'))
        result=dict(weights=w.tolist(),train=int(fit.sum()),q80=q)
        for title,k in [('development',dev),('test',test),('geographic',geo)]:
            mae=lambda z:float(np.mean(abs(y[k]-z[k])))
            err=np.abs(y[k]-v[k])
            uid,idx=np.unique(ids[k],return_inverse=True)
            per_lake=np.bincount(idx,weights=np.abs(y[k]-prior[k])-err)/np.bincount(idx)
            boots=np.random.default_rng(754).choice(per_lake,(1000,len(uid))).mean(axis=1)
            result[title]=dict(lakes=len(uid),n=int(k.sum()),mae=mae(v),baseline_mae=mae(prior),control_mae=mae(c),
                rho=float(spearmanr(v[k],y[k]).statistic),within80=float(np.mean(gap[k]<=q)),lake_ci95=np.percentile(boots,[2.5,97.5]).tolist())
        result['enabled']=all(s['n']>=75 and s['lakes']>=20 and s['mae']<min(s['baseline_mae'],s['control_mae']) for s in [result[k]for k in ('development','test','geographic')])
        print(name,result['enabled'],[(k,*(round(result[k][v],4)for v in ('mae','baseline_mae','control_mae'))) for k in ('development','test','geographic')])
        results[name]=result
    (DATA/'AlgaDoc-alignment.json').write_text(json.dumps(results,indent=1,allow_nan=False))
if __name__=='__main__':train()
