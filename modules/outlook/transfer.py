"""Cross-platform forecast evaluation against future weekly CCI targets.

Observations (not labels) come from Aqua LST, OLCI CHL_NN/TSM_NN or GLCD250-MOD.
Hold out full 5-degree tiles throughout. Fixed thresholds, no tuning on final year.
This is a hindcast using product-version data and simulated dissemination lags.
"""
import numpy as np
from scipy.stats import spearmanr
from collections import defaultdict,Counter
from sklearn.linear_model import LogisticRegression
import json,gzip,math,time
from .archive import day,iso,load,DATA,CACHE
from .forecast import read,archive
from .features import build,bounds,HORIZONS,NAMES
from .fresh import olci,thermal,glcd
from .updated import vector,infer,MIN_AGE,MAX_AGE,eligibility
from .train import metrics
from .field import save

def colocate(source,a,b):
    # Temperature is a composite. Compare with the mean of CCI observations inside it.
    if not len(a) or not len(b):return np.empty((0,3))
    if source=='aqua':
        # MODIS composites always begin at 1 + 8*k, including the short final one.
        jan=np.array([day(iso(v)[:4]+'-01-01')for v in b[:,0]])
        first=jan+8*((b[:,0]-jan)//8)
        lo,hi=np.searchsorted(a[:,0],[first,b[:,0]+1])
        total=np.r_[0,a[:,2].cumsum()]
        mask=hi>lo
        return np.column_stack([b[mask,0],b[mask,3],(total[hi[mask]]-total[lo[mask]])/(hi[mask]-lo[mask])])
    d,r,s=np.intersect1d(a[:,0],b[:,0],return_indices=True)
    return np.column_stack([d,b[s,3],a[r,1]])

def stats(p):
    if len(p)<3:return dict(n=len(p))
    x,y=p[:,1:].T
    rho=float(spearmanr(x,y).statistic) if min(np.ptp(x),np.ptp(y))>0 else None
    return dict(n=len(x),rho=round(rho,4) if rho is not None else None,mae=round(float(np.mean(abs(x-y))),4),
                bias=round(float(np.mean(x-y)),4),start=iso(p[:,0].min()),end=iso(p[:,0].max()))
def local(source,a,b):
    p=colocate(source,a,b)
    train=p[p[:,0]<day('2020-01-01')]
    future=p[p[:,0]>=day('2020-01-01')]
    data=dict(fit=len(train),test=stats(future),total=len(p))
    if len(train)<30 or len(future)<20:return data,p
    if source=='aqua':
        shift=float(np.median(train[:,2]-train[:,1]))
        corrected=future[:,1]+shift
    else:
        shift=float(np.median(np.log(train[:,2]+.1)-np.log(train[:,1]+.1)))
        corrected=np.maximum(0,(future[:,1]+.1)*np.exp(shift)-.1)
    mae=float(np.mean(abs(corrected-future[:,2])))
    base=float(np.mean(abs(np.median(train[:,2])-future[:,2])))
    valid=(data['test'].get('rho') or 0)>=.4 and mae<base
    data.update(shift=round(shift,6),adjusted_mae=round(mae,4),median_mae=round(base,4),passed=bool(valid))
    return data,p

def matches(source,obs,m):
    rows=[]
    comparisons={}
    pairs=[]
    for i,b in obs.items():
        if i not in read('lakes') or i not in archive().NameToInfo:continue
        a=load(archive(),i)
        b=b[b[:,0]<day('2023-01-01')]
        if not len(b):continue
        comp,paired=local(source,a,b)
        if comp['total']:
            comparisons[i]=comp
            pairs.append(paired)
        if i not in m:continue
        eligible=(b[:,1]>=.25*b[:,2]) if source!='glcd' else np.ones(len(b),bool)
        if source=='olci':eligible&=(b[:,3]>=.01)&(b[:,3]<=300)
        b=b[eligible]
        if not len(b):continue
        f=m[i]
        idx=np.searchsorted(b[:,0],f[:,1]-MIN_AGE[source],side='right')-1
        mask=(idx>=0)&(f[:,1]-b[idx,0]<=MAX_AGE)
        for r,w in zip(f[mask],b[idx[mask]]):
            features=dict(zip(NAMES,r[6:]))
            age=r[1]-w[0]
            x=vector(source,features,age,w[3],w[4],w[6] if source=='olci' else None)
            rows.append([*r[:6],features['recent_season_rate'],w[0],*x])
    report=dict(lakes=len(pairs),agreements=sum(bool(r.get('passed')) for r in comparisons.values()),
                summary=stats(np.concatenate(pairs)) if pairs else dict(n=0))
    if source=='glcd':
        report['post2022']=post2022(obs,comparisons)
    return np.array(rows),comparisons,report

def post2022(obs,comparisons):
    # Score the frozen CCI 'optical' model on an independent proxy. No synthesized temperature/turbidity.
    from .validation import scores
    blocks=defaultdict(list)
    for i,test in comparisons.items():
        if not test.get('passed'):continue
        a=load(archive(),i)
        meta=read('lakes')[i]
        b=obs[i]
        newer=b[b[:,0]>=day('2023-01-01')].copy()
        if not len(newer):continue
        newer[:,1]=np.maximum(0,(newer[:,3]+.1)*math.exp(test['shift'])-.1)
        for h in HORIZONS:
            t=np.arange(day('2023-01-01'),day('2025-01-01')-h-6,7)
            r=build(a,meta,t,h)
            if not r:continue
            X,valid,p80,_=r
            y,n=bounds(newer,t,h)
            prev=np.searchsorted(newer[:,0],t-2)-1
            age=t-newer[prev,0]
            ok=valid&(n>=1)&(prev>=0)&(age<=30)
            if not ok.any():continue
            # Dynamic prediction learned only from pre-2021 CCI; adjust by prior calibrated GLCD.
            X[:,NAMES.index('chl_ratio')]=newer[prev,1]/p80
            X[:,NAMES.index('temp_age')]=age
            blocks[h].append(np.column_stack([np.full(len(X),int(i)),t,y>p80,X])[ok])
    report={}
    for h,groups in blocks.items():
        a=np.concatenate(groups)
        model=read('optical-models')['optical'+str(h)]
        pred=scores(model,a[:,[3+NAMES.index(f) for f in model['features']]])
        report[str(h)]=metrics(a[:,2],pred,a[:,3+NAMES.index('recent_season_rate')],a[:,0])
    return report

def learn(rows,h):
    if len(rows)==0:return {'enabled':False}
    a=rows[rows[:,2]==h]
    ids,dates,_,hold,nobs,y,base,sensed=a[:,:8].T
    X=a[:,8:]
    fit=(hold==0)&(dates+h+6<day('2021-01-01'))
    dev=(hold==0)&(dates>=day('2021-01-01'))&(dates+h+6<day('2022-01-01'))
    test=(dates>=day('2022-01-01'))
    geographic=test&(hold==1)
    report=dict(enabled=False,train=int(fit.sum()),train_lakes=len(set(ids[fit])),train_days=len(set(zip(ids[fit],sensed[fit]))),
                development_n=int(dev.sum()),test_n=int(test.sum()))
    if fit.sum()<250 or min(y[fit].sum(),fit.sum()-y[fit].sum())<25 or report['train_lakes']<20:return report
    def model(x):
        return LogisticRegression(C=.1,max_iter=250).fit(x[fit],y[fit])
    control=model(X[:,:3]).predict_proba(X[:,:3])[:,1]
    clf=model(X)
    p=clf.predict_proba(X)[:,1]
    report.update(weights=clf.coef_[0].tolist(),intercept=float(clf.intercept_[0]))
    assert abs(infer(report,X[-1])-p[-1])<1e-8
    def check(k):
        if not k.any():return None
        result=metrics(y[k],p[k],base[k],ids[k])
        result['control_brier']=float(((y[k]-control[k])**2).mean())
        result['lake_dates']=len(set(zip(ids[k],sensed[k])))
        result['input_start']=iso(sensed[k].min())
        result['input_end']=iso(sensed[k].max())
        return result
    report.update(development=check(dev),test=check(test),geographic=check(geographic),stricter=check(test&(nobs>=2)),kinneret=check(test&(ids==1414)))
    def passes(section):
        return section and section['lakes']>=15 and section['lake_dates']>=60 and section['brier']<min(section['control_brier'],section['season_brier'])
    if all(passes(report[k]) for k in ('development','test','geographic')):
        report['priority']=report['development']['skill']
        report['enabled']=True
    return report

def run():
    data=np.load(CACHE/'matrix.npy',mmap_mode='r')
    # prepare.make emits contiguous blocks per lake.
    m={str(int(x[0,0])):x for x in np.split(data,np.flatnonzero(np.diff(data[:,0]))+1)}
    assert sum(len(x) for x in m.values())==len(data)
    report={str(h):{} for h in HORIZONS}
    report['comparisons']={}
    all_local={}
    for name,source in [('olci',olci),('aqua',thermal),('glcd',glcd)]:
        a,v,r=matches(name,source()[0],m)
        all_local[name]=v
        report['comparisons'][name]=r
        print(name,len(a),r['summary'],r['agreements'])
        for h in HORIZONS:
            s=learn(a,h)
            report[str(h)][name]=s
            print(name,h,s.get('train'),s.get('train_lakes'),s.get('enabled'),[(s.get(k) or {}).get('skill') for k in ('development','test','geographic')])
    from .lag_trial import run as stress_test
    stress_test(report)
    save('agreements',all_local)
    (DATA/'AlgaDoc-transfer.json').write_text(json.dumps(report,allow_nan=False,indent=1))
if __name__=='__main__':run()
