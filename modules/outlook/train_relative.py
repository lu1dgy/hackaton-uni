"""AlgaDoc-optical-protocol.md. Gate on held-out tiles and epochs, without tuning."""
from .archive import DATA,CACHE,day,iso
from .train import metrics
from .field import save
from .features import NAMES
from .fresh import olci
from .relative import deviation,adjusted
from scipy.special import expit
from scipy.optimize import minimize_scalar
import numpy as np,json

def run():
    data=np.load(CACHE/'matrix.npy',mmap_mode='r')
    groups={str(int(x[0,0])):x for x in np.split(data,np.flatnonzero(np.diff(data[:,0]))+1)}
    ref={};parts=[]
    for i,b in olci()[0].items():
        if i not in groups:continue
        good=(b[:,1]>=np.maximum(3,b[:,2]*.25))&(b[:,3]>=.01)&(b[:,3]<=300)
        b=b[good]
        if len(b)<3:continue
        ref[i]=[[iso(r[0]),r[3]]for r in b]
        a=groups[i]
        last=np.searchsorted(b[:,0],a[:,1]-3,side='right')-1
        end=np.searchsorted(b[:,0],a[:,1]-30)
        for j in np.flatnonzero((end>=3)&(last>=end)):
            r=b[last[j]]
            x=deviation(r[3],a[j,1]-r[0],b[:end[j],3].tolist())
            parts.append([*a[j,:6],a[j,6+NAMES.index('recent_season_rate')],x,r[0]])
    save('relative-history',ref)
    output={}
    for h in (14,30):
        a=np.asarray([row for row in parts if row[2]==h])
        i,t,_,hold,n,y,p,x,last=a.T
        fit=(t+h+6<day('2021-01-01'))&(hold==0)
        dev=(t>=day('2021-01-01'))&(t+h+6<day('2022-01-01'))&(hold==0)
        test=t>=day('2022-01-01')
        geo=test&(hold==1)
        baseline=np.log(np.clip(p,1e-9,1-1e-9)/np.clip(1-p,1e-9,1-1e-9))
        def objective(b):
            z=baseline[fit]+x[fit]*b
            return np.sum(np.logaddexp(0,z)-y[fit]*z)+10*b*b
        b=float(minimize_scalar(objective).x)
        pred=np.array([adjusted(v,k,b)for v,k in zip(p,x)])
        assert np.allclose(pred,expit(baseline+x*b),atol=1e-6)
        result=dict(coefficient=b,train=int(fit.sum()),train_lakes=len(set(i[fit])),train_inputs=len(set(zip(i[fit],last[fit]))))
        for key,ix in [('development',dev),('test',test),('geographic',geo),('two_or_more_days',test&(n>=2))]:
            if ix.any():result[key]=metrics(y[ix],pred[ix],p[ix],i[ix])
        checks=('development','test','geographic')
        result['enabled']=bool(result['train']>=200 and b>0 and all(k in result and result[k]['lakes']>=20 and result[k]['brier']<result[k]['season_brier'] for k in checks) and result['test']['lake_ci95'][0]>0)
        print(h,result['train'],b,result['enabled'])
        for k in checks:
            r=result.get(k,{})
            print(k,r.get('n'),r.get('lakes'),r.get('brier'),r.get('season_brier'),r.get('lake_ci95'))
        output[str(h)]=result
    (DATA/'AlgaDoc-relative.json').write_text(json.dumps(output,allow_nan=False,indent=1))
if __name__=='__main__':run()
