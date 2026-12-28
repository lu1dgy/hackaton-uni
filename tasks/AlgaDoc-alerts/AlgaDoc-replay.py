"""AlgaDoc. Replay alerts for an exact daily chlorophyll crossing, without imputing targets."""
from collections import Counter
import datetime as dt
import hashlib
import json
import gzip
import io
from pathlib import Path
import subprocess
import sys
import zipfile

import numpy as np
from scipy.special import expit
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score,roc_auc_score
from sklearn.preprocessing import StandardScaler

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT))
from modules.outlook.prepare import held
from modules.outlook.archive import day,iso
from modules.outlook.features import phase

REV='f43cb8066ea744fa1991b794d11fa74de92f9569'
BASE='modules/outlook/data/AlgaDoc-'
START,DEV,TEST,END=map(day,('2017-01-01','2022-01-01','2023-01-01','2025-01-01'))
FIELDS=['season_onset','season_high','log_pairs','log_days','ratio','age','dispersion',
        'slope','slope_missing','month_mean','month_high','month_days']
MODELS={'season':4,'last':7,'trend':12}
LABELS=['train','threshold','time','geography']
SCHEMA=['lake','block','split','issue','target','last_day','state','event']+FIELDS
W=8
DIGESTS={}


def fetch(name):
    p=BASE+name
    raw=subprocess.check_output(['git','show',REV+':'+p],cwd=ROOT)
    DIGESTS[name]=hashlib.sha256(raw).hexdigest()
    return raw


def data():
    sites={**json.loads(fetch('lakes.json')),**json.loads(gzip.decompress(fetch('more-lakes.json.gz')))}
    out={}
    with zipfile.ZipFile(io.BytesIO(fetch('GLCD.zip')))as z:
        for key in sorted(z.namelist(),key=int):
            x=np.frombuffer(z.read(key),dtype='<f4').reshape(3,-1).T.astype(float)
            x=x[x[:,0]>=day('2002-01-01')]
            t=x[:,0].astype(int)
            if (np.any(np.diff(t)<=0) or np.any(t!=x[:,0]) or np.any(x[:,1:]<0) or
                    not np.isfinite(x).all() or len(t)==0 or t[-1]>=END):raise ValueError(key)
            ref=x[t<START]
            if len(ref)<60 or np.ptp(ref[:,0])<730:continue
            p50,p80=np.percentile(ref[:,1],[50,80])
            if p80<=p50:continue
            lat,lon=sites[key][:2]
            blk=int((lat+90)//5)*100+int((lon+180)//5)
            out[int(key)]=(x,p80,blk,held(lat,lon))
    return out


def historical(ref,p80):
    t=ref[:,0].astype(int)
    exceed=ref[:,1]>p80
    observed=np.r_[False,np.diff(t)==1]
    onset=exceed&observed&~np.roll(exceed,1)
    k=phase(t).astype(int)
    counts=np.zeros((366,4))
    np.add.at(counts,k,np.column_stack([onset,observed,exceed,np.ones(len(t))]))
    center=np.arange(366)
    near=np.abs((center[:,None]-center[None,:]+182.62125)%365.2425-182.62125)<=28
    hit,pairs,high,days=(near@counts).T
    return np.column_stack(((hit+1)/(pairs+20),(high+2)/(days+10),np.log1p(pairs),np.log1p(days)))


def features(x,p80,d,h,lag,season):
    t=x[:,0].astype(int)
    bound=d-lag
    j=np.searchsorted(t,bound,side='right')-1
    if j.min()<0:raise ValueError('Missing reference')
    age=bound-t[j]
    if (age<0).any():raise AssertionError('leak')
    # State 1 = stale, 2 = last reading was high. Both abstain and still contribute misses.
    state=np.where(age>10,1,np.where(x[j,1]>p80,2,0))
    level=x[:,1]/p80
    delta=t[j]-t[j-1]
    no_prior=(j==0)|(t[j-1]<bound-29)
    change=np.where(no_prior,0,(level[j]-level[j-1])/np.maximum(1,delta))
    start=np.searchsorted(t,bound-29)
    cnt=j+1-start
    def mean(v):
        z=np.r_[0.,np.cumsum(v)]
        return (z[j+1]-z[start])/np.maximum(1,cnt)
    f=np.column_stack([season[phase(d+h).astype(int)],level[j].clip(0,4),age,
        (x[j,2]/p80).clip(0,4),change.clip(-2,2),no_prior,mean(level.clip(0,4)),mean(level>1),np.log1p(cnt)])
    return t[j],state,f


def arrays(all_data,h,lag):
    groups=[]
    for key,(x,p80,block,is_held) in all_data.items():
        d=np.arange(TEST if is_held else START,END-h)
        d=d[(((d+h)<DEV)|(d>=DEV))&(((d+h)<TEST)|(d>=TEST))]
        split=np.where(d<DEV,0,np.where(d<TEST,1,3 if is_held else 2))
        target=d+h
        t=x[:,0].astype(int)
        fl=np.full(END,-1,dtype=np.int8)
        fl[t]=x[:,1]>p80
        today,yesterday=fl[target],fl[target-1]
        y=np.where((today<0)|(yesterday<0),-1,(today==1)&(yesterday==0))
        season=historical(x[t<START],p80)
        last,state,f=features(x,p80,d,h,lag,season)
        arr=np.column_stack((np.full(len(d),key),np.full(len(d),block),split,d,target,last,state,y,f))
        use=(split>0)|((state==0)&(y>=0))
        groups.append(arr[use].astype('f4'))
    z=np.vstack(groups)
    if not np.isfinite(z).all() or z.shape[1]!=len(SCHEMA):raise ValueError('shape')
    if np.intersect1d(z[z[:,2]<2,1],z[z[:,2]==3,1]).size:raise ValueError('spatial split')
    if np.any(z[:,5]>z[:,3]-lag):raise ValueError('latency')
    return z


def fit(z):
    train=z[z[:,2]==0].astype(float)
    if (train[:,6]!=0).any() or train[:,7].min()<0:raise ValueError('invalid training')
    x,y=train[:,W:],train[:,7]
    model={}
    dev=z[(z[:,2]==1)&(z[:,6]==0)].astype(float)
    for name,k in MODELS.items():
        s=StandardScaler().fit(x[:,:k])
        clf=LogisticRegression(C=.1,max_iter=500,tol=1e-8).fit(s.transform(x[:,:k]),y)
        if clf.n_iter_[0]>=500:raise ValueError('convergence')
        weights=clf.coef_[0]/s.scale_
        intercept=clf.intercept_[0]-s.mean_@weights
        pred=expit(dev[:,W:W+k]@weights+intercept)
        if not np.allclose(clf.predict_proba(s.transform(dev[:,W:W+k]))[:,1],pred,atol=1e-10,rtol=0):raise ValueError('parity')
        model[name]=dict(intercept=float(intercept),weights=weights.tolist(),threshold=float(np.quantile(pred,.9)),
                         dev_days=len(dev),dev_alerts=int((pred>np.quantile(pred,.9)).sum()))
    return dict(train_labels=len(y),train_events=int(y.sum()),train_lakes=len(np.unique(train[:,0])),models=model)


def cluster(z,gain):
    _,first,idx=np.unique(z[:,0],return_index=True,return_inverse=True)
    lake=np.bincount(idx,weights=gain)/np.bincount(idx)
    _,tile=np.unique(z[first,1],return_inverse=True)
    blocks=np.bincount(tile,weights=lake)/np.bincount(tile)
    ci=np.percentile(np.random.default_rng(1273).choice(blocks,(4000,len(blocks))).mean(axis=1),[2.5,97.5])
    return dict(tiles=len(blocks),lakes=len(lake),equal_lake_gain=float(lake.mean()),equal_tile_gain=float(blocks.mean()),
                ci95=ci.tolist())


def ratio(a,b):
    return float(a/b) if b else None


def assess(z,models):
    ok=z[:,6]==0
    known=z[:,7]>=0
    actual=z[:,7]==1
    obs=z[ok].astype(float)
    scored=obs[:,7]>=0
    valid=obs[scored]
    y=valid[:,7]
    n=int(actual.sum())
    result=dict(calendar_lakes=len(np.unique(z[:,0])),issue_days=len(z),eligible=int(ok.sum()),
                known_days=int(known.sum()),scored=len(valid),eligible_lakes=len(np.unique(obs[:,0])),
                event_lakes=len(np.unique(z[actual,0])),observed_onsets=n,
                missed_stale=int((actual&(z[:,6]==1)).sum()),missed_high=int((actual&(z[:,6]==2)).sum()),
                eligible_onsets=int(y.sum()),methods={})
    losses={}
    for key,m in models.items():
        w=m['weights']
        risk=expit(obs[:,W:W+len(w)]@w+m['intercept'])
        alerts=risk>m['threshold']
        called=alerts[scored]
        tp=int((called&(y==1)).sum())
        fp=int((called&(y==0)).sum())
        unknown=int((alerts&~scored).sum())
        p=risk[scored]
        loss=(p-y)**2
        losses[key]=loss
        assert tp+fp+unknown==int(alerts.sum()) and int(y.sum())+result['missed_stale']+result['missed_high']==n
        result['methods'][key]=dict(alerts=int(alerts.sum()),unverified=unknown,detected=tp,missed=n-tp,
                false_alerts=fp,precision=ratio(tp,tp+fp),false_share=ratio(fp,tp+fp),recall=ratio(tp,n),
                eligible_recall=ratio(tp,y.sum()),fpr=ratio(fp,len(y)-y.sum()),alerts_per_100_days=100*float(alerts.mean()),
                brier=float(loss.mean()),auc=float(roc_auc_score(y,p)),ap=float(average_precision_score(y,p)))
    result['season_minus_trend']=cluster(valid,losses['season']-losses['trend'])
    result['last_minus_trend']=cluster(valid,losses['last']-losses['trend'])
    return result


def main():
    inputs=data()
    out=dict(data_revision=REV,source_sha256=DIGESTS,columns=SCHEMA,base_lakes=len(inputs),issued='2026-12-28',
             resolution='calendar_day',live=False,outcome='Crossing of the GLCD250-MOD local daily P80',runs=[])
    for lag in (3,0):
        for h in (1,2,3):
            z=arrays(inputs,h,lag)
            run=dict(lead_days=h,assumed_latency_days=lag,**fit(z))
            for k in (2,3):
                r=assess(z[z[:,2]==k],run['models'])
                run[LABELS[k]]=r
                a=r['methods']['trend']
                print(lag,h,LABELS[k],r['observed_onsets'],a['detected'],a['missed'],a['false_alerts'],a['unverified'],round(a['auc'],4))
            out['runs'].append(run)
            del z
    out['script_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    (HERE/'AlgaDoc-replay.json').write_text(json.dumps(out,allow_nan=False,indent=1)+'\n')


if __name__=='__main__':main()
