"""Train robust seasonal corrections on 2018–2020. Separate 2021 and 2022 by target date."""
from .watertrend import *
from .forecast import archive,read
from .archive import DATA,CACHE,load
from .fresh import olci,thermal
from .features import bounds
from .prepare import held
from .updated import MIN_AGE
from scipy.optimize import minimize
from collections import defaultdict

def pairs(sensor,feed,variables):
    output=defaultdict(list)
    for i,b in feed.items():
        if i not in read('lakes'):continue
        a=load(archive(),i)
        if len(a)<60:continue
        b=b[(b[:,0]<day('2023-01-01'))&(b[:,1]>=.25*b[:,2])]
        if sensor=='olci':b=b[(b[:,3]>=.01)&(b[:,3]<=300)]
        if not len(b):continue
        t=np.arange(day('2018-01-07'),day('2023-01-01'),7)
        j=np.searchsorted(b[:,0],t-MIN_AGE[sensor],side='right')-1
        keep=(j>=0)&(t-b[j,0]<=30)
        t,j=t[keep],j[keep]
        if not len(t):continue
        spatial=held(*read('lakes')[i][:2])
        for h in (14,30):
            gaps=[day(str(y)+'-01-01') for y in (2021,2022,2023)]
            eligible=(t+h+6<gaps[2])&~((t<gaps[0])&(t+h+6>=gaps[0]))&~((t<gaps[1])&(t+h+6>=gaps[1]))
            y,n=bounds(a,t,h)
            for s in np.flatnonzero(eligible&(n>0)):
                sample=b[j[s]]
                before=climatology(a,t[s],sample[0]-(3 if sensor=='aqua' else 0))
                expected=climatology(a,t[s],t[s]+h+3)
                if before is None or expected is None:continue
                future=a[(a[:,0]>=t[s]+h)&(a[:,0]<t[s]+h+7)]
                for var in variables:
                    col=TARGETS[var][1]
                    label=np.median(future[:,col])
                    x,base=features(var,sample,expected,before,t[s]-sample[0])
                    output[var+str(h)].append([int(i),t[s],spatial,n[s],sample[0],base,label,*x])
    return {k:np.asarray(v) for k,v in output.items()}

def solve(var,a):
    ids,t,heldout,n,sampled,base,y=a[:,:7].T
    x=a[:,7:]
    train=(t<day('2021-01-01'))&(heldout==0)
    dev=(t>=day('2021-01-01'))&(t<day('2022-01-01'))&(heldout==0)
    test=(t>=day('2022-01-01'))
    geo=test&(heldout==1)
    out=dict(train=int(train.sum()),train_lakes=len(set(ids[train])),enabled=False)
    if train.sum()<250 or dev.sum()<100 or test.sum()<100:return out
    def fit(n):
        d=x[train,:n]
        delta=y[train]-base[train] if var=='temperature' else np.log((y[train]+.1)/(base[train]+.1))
        # Robust absolute-loss approximation, regularised without selecting on the test set.
        def fun(w):
            residual=d@w-delta
            loss=np.sqrt(residual**2+.01)
            return loss.sum()+5*w@w,d.T@(residual/loss)+10*w
        obj=minimize(fun,np.zeros(n),jac=True,method='L-BFGS-B')
        if not obj.success:raise ValueError('Residual fit failed')
        return obj.x
    w=fit(x.shape[1])
    ctrl=fit(4)
    predicted=predict(var,x,base,w)
    control=predict(var,x[:,:4],base,ctrl)
    err=np.abs(predicted-y)
    quantile=float(np.quantile(err[dev],.80,method='higher'))
    out.update(weights=w.tolist(),q80=quantile)
    for label,k in [('development',dev),('test',test),('geographic',geo),('two_days',test&(n>=2)),('kinneret',test&(ids==1414))]:
        if not k.any():continue
        masked=err[k]
        reference=np.abs(y[k]-base[k])
        withctrl=np.abs(y[k]-control[k])
        uid,ix=np.unique(ids[k],return_inverse=True)
        lake=np.bincount(ix,weights=reference-masked)/np.bincount(ix)
        boot=np.random.default_rng(837).choice(lake,(1000,len(lake))).mean(1)
        out[label]=dict(lakes=len(uid),n=len(masked),mae=float(masked.mean()),baseline_mae=float(reference.mean()),
           control_mae=float(withctrl.mean()),within80=float(np.mean(masked<=quantile)),lake_ci95=np.percentile(boot,[2.5,97.5]).tolist(),
           input_dates=len(set(zip(ids[k],sampled[k]))))
    def passes(k):
        s=out.get(k,{})
        return s.get('lakes',0)>=15 and s['input_dates']>=40 and s['mae']<min(s['baseline_mae'],s['control_mae'])
    out['enabled']=all(passes(k) for k in ('development','test','geographic'))
    return out

def train():
    import json
    report={}
    for src,data,names in [('aqua',thermal,['temperature']),('olci',olci,['chlorophyll','turbidity'])]:
        results=pairs(src,data()[0],names)
        for key,a in results.items():
            r=solve(key[:-2],a)
            report[key]=r
            print(key,r['enabled'],[(k,v['lakes'],*[round(v[c],4)for c in ('mae','baseline_mae','control_mae')])for k,v in r.items() if isinstance(v,dict) and k in ('development','test','geographic')])
    (DATA/'AlgaDoc-water-trends.json').write_text(json.dumps(report,allow_nan=False,indent=1))
if __name__=='__main__':train()
