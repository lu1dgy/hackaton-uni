"""Retrospective OC3 onset experiment. The fixed design is in AlgaDoc-OC3.md."""
from collections import Counter
import datetime as dt
import json,zipfile,hashlib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score,average_precision_score
from sklearn.preprocessing import StandardScaler
from .forecast import DATA,read
from .archive import day,iso
from .features import phase
from .field import save

END=day('2026-12-28')  # exclusive, also for future reproductions
START=day('2020-01-01')
CAL=day('2024-01-01')
TEST=day('2025-01-01')
MODELS={'season':4,'latest':8,'change':12}

def load():
    index=read('alpine-index')
    out={}
    with zipfile.ZipFile(DATA/'AlgaDoc-alpine.zip')as z:
        for path in sorted(z.namelist()):
            if not path.startswith('chla/'):continue
            key=path.split('/')[1]
            lake=index[key]['location']
            block=int((lake['lat']+90)//5)*100+int((lake['lon']+180)//5)
            x=[]
            for d,v,n,total,stamp,s,p10,p90 in json.loads(z.read(path)):
                when=dt.datetime.fromisoformat(stamp.replace('Z','+00:00'))
                assert str(when.date())==d and when.utcoffset()==dt.timedelta(0)
                assert s.startswith('OC3_chla_') and n>=max(3,total*.25) and .01<=v<=300 and p90>=p10
                if day(d)<END:x.append([day(d),v,n/total,(p90-p10)/(v+.1),when.hour+when.minute/60+when.second/3600])
            a=np.asarray(x)
            if not len(a):continue
            assert np.all(np.diff(a[:,0])>0)
            ref=a[a[:,0]<START]
            if len(ref)<60 or np.ptp(ref[:,0])<730:continue
            p50,limit=np.percentile(ref[:,1],[50,80])
            if limit<=p50:continue
            out[key]=(block,a,limit)
    return out

def build(sites,h,delay):
    inputs=[]
    for key,(tile,a,limit) in sites.items():
        d,v,coverage,spread,hour=a.T
        issued=np.arange(START,END-h)
        target=issued+h
        # Remove cases straddling a split, whether or not the target is observable.
        issued=issued[~(((issued<CAL)&(target>=CAL))|((issued<TEST)&(target>=TEST)))]
        target=issued+h
        assigned=np.searchsorted(d,target,side='right')-1
        measured=(d[assigned]==target)&(d[assigned-1]==target-1)&(assigned>0)
        cross=(v[assigned]>limit)&(v[assigned-1]<=limit)
        label=np.where(measured,cross.astype(float),np.nan)
        j=np.searchsorted(d+hour/24,issued-delay,side='right')-1
        # By construction every retained lake has pre-2020 history.
        assert np.all(j>=0) and np.all(d[j]+hour[j]/24+delay<=issued)
        age=issued-d[j]-hour[j]/24
        allowed=(age-delay<=10)&(v[j]<=limit)
        earlier=np.maximum(0,j-1)
        exists=(j>0)&(d[earlier]+hour[earlier]/24>issued-delay-30)
        lo=np.searchsorted(d+hour/24,issued-delay-30,side='right')
        n=j-lo+1
        logx=np.log((v+.1)/(limit+.1))
        cum=np.r_[0,logx.cumsum()]
        prev=np.where(exists,(logx[j]-logx[earlier])/np.maximum(1,d[j]-d[earlier]),0)
        mean=(cum[j+1]-cum[lo])/np.maximum(n,1)
        ref=d<START
        r=d[ref];above=v[ref]>limit
        selected=np.abs((phase(target)[:,None]-phase(r)[None,:]+182.62125)%365.2425-182.62125)<=28
        pairs=np.r_[False,np.diff(r)==1]
        transitions=pairs&above&~np.r_[False,above[:-1]]
        nr=selected.sum(axis=1);npair=selected@pairs.astype(float)
        seasonal=(selected@above.astype(float)+1)/(nr+5)
        start=(selected@transitions.astype(float)+.5)/(npair+5)
        attributes=np.column_stack([start,seasonal,np.log1p(nr),np.log1p(npair),logx[j],age,coverage[j],spread[j],
                                    prev,np.log1p(n),mean,~exists])
        # Times of outcome images are used for scoring, never as features.
        inputs.append(np.column_stack([np.full(len(target),int(key)),np.full(len(target),tile),issued,
                       label,allowed,(d[assigned]-issued)*24+hour[assigned],age*24,*attributes.T]))
    return np.concatenate(inputs)

def score(y,p,threshold,allowed,mask,lead,time_since,ids,tiles):
    known=mask&np.isfinite(y)
    signal=mask&allowed&(p>threshold)
    paired=known&allowed
    event=known&(y==1)
    tp=event&signal
    fp=known&signal&~event
    pos=int(event.sum())
    def fraction(n,d):return float(n/d)if d else None
    def times(a):return np.percentile(a,[10,50,90]).round(2).tolist()if a.size else None
    result=dict(lakes=len(set(ids[mask])),tiles=len(set(tiles[mask])),potential=int(mask.sum()),eligible=int((mask&allowed).sum()),
        known=int(known.sum()),target_events=pos,missed=int((event&~signal).sum()),
        missed_no_eligible_input=int((event&~allowed).sum()),true_alerts=int(tp.sum()),false_alerts=int(fp.sum()),
        unverified_alerts=int((signal&~known).sum()),all_alerts=int(signal.sum()),assessed=int(paired.sum()),
        recall=fraction(tp.sum(),pos),precision=fraction(tp.sum(),tp.sum()+fp.sum()),alert_fraction=fraction(signal.sum(),(mask&allowed).sum()),
        hours_before_positive_image_p10_p50_p90=times(lead[tp]),age_hours_at_issue_p10_p50_p90=times(time_since[signal]))
    assert result['missed']+result['true_alerts']==pos
    assert int(signal.sum())==result['unverified_alerts']+result['true_alerts']+result['false_alerts']
    result.update(brier=float(np.mean((p[paired]-y[paired])**2))if paired.any()else None,auc=None,ap=None)
    if len(set(y[paired]))==2:
        result.update(auc=float(roc_auc_score(y[paired],p[paired])),ap=float(average_precision_score(y[paired],p[paired])))
    return result

def run_one(data,h,delay):
    ids,tile,d,y,ok,lead,since=data[:,:7].T
    allowed=ok>0
    x=data[:,7:]
    assert np.isfinite(x).all() and len(x[0])==12
    assert np.all(lead[y==1]>=24*h)and np.all(lead[y==1]<24*(h+1))
    train=(d+h<CAL)&allowed&np.isfinite(y)
    calibration=(d>=CAL)&(d+h<TEST)&allowed
    test=d>=TEST
    assert (d[train]+h).max()<d[calibration].min() and (d[calibration]+h).max()<d[test].min()
    models={};result={}
    for name,width in MODELS.items():
        for split in ('temporal','spatial'):
            values=np.zeros(len(data))
            cuts=np.zeros(len(data))
            accepted=np.zeros(len(data),dtype=bool)
            parts=[];saved=[]
            for block in ([None] if split=='temporal'else np.unique(tile)):
                region=tile==block if block is not None else np.ones(len(data),bool)
                pool=~region if block is not None else region
                fit=train&pool
                cal=calibration&pool
                use=test&region
                if not use.any():continue
                if block is not None:
                    assert not set(ids[use])&set(ids[fit|cal])and not set(tile[use])&set(tile[fit|cal])
                row=dict(held=None if block is None else int(block),train=int(fit.sum()),positives=int(y[fit].sum()),
                         train_lakes=len(set(ids[fit])),tuning_issues=int(cal.sum()),test_lakes=len(set(ids[use])))
                parts.append(row)
                if min(row['positives'],row['train']-row['positives'])<20 or not cal.any():
                    row['reason']='insufficient_training';continue
                scale=StandardScaler().fit(x[fit,:width])
                z=scale.transform(x[:,:width])
                model=LogisticRegression(C=.1,max_iter=500).fit(z[fit],y[fit])
                cut=float(np.quantile(model.predict_proba(z[cal])[:,1],.9))
                row['threshold']=cut
                accepted[use]=True
                values[use]=model.predict_proba(z[use])[:,1]
                cuts[use]=cut
                saved.append(dict(**row,scale=scale.scale_.tolist(),center=scale.mean_.tolist(),
                                  weights=model.coef_[0].tolist(),bias=float(model.intercept_[0])))
            result.setdefault(split,{})[name]=dict(folds=parts,status='evaluated' if accepted.any() else 'insufficient_training',
                        all_test_events=int((test&(y==1)).sum()),excluded_lakes=len(set(ids[test&~accepted])),
                        excluded_events=int((test&~accepted&(y==1)).sum()),**score(y,values,cuts,allowed,accepted,lead,since,ids,tile))
            models.setdefault(split,{})[name]=saved
    return result,models

def run():
    sites=load()
    with zipfile.ZipFile(DATA/'AlgaDoc-alpine.zip')as z:
        proof={k:hashlib.sha256(z.read(k)).hexdigest()for k in sorted(z.namelist())if k.startswith('chla/')}
    report=dict(archive_sha256=hashlib.sha256(json.dumps(proof,sort_keys=True).encode()).hexdigest(),source='Alplakes, Eawag (CC BY 4.0) · OC3',target='First observed crossing of local 2016–19 P80 on adjacent UTC dates.',
          issue='00:00 UTC',delay='Simulated delivery after 24 or 72 hours. Time to positive image is not biological onset time.',
          train=['2020-01-01','2023-12-31'],threshold_year=2024,test=['2025-01-01',iso(END-1)],eligible_lakes=len(sites),
          event_scope='Sparse observations. False alarms are counted only on known outcomes. All confirmed transitions enter recall.',
          operational=False,thresholds={k:float(row[-1])for k,row in sites.items()},results={})
    models={}
    for delay in (1,3):
        for h in (1,2,3):
            k=f'lag{delay*24}_lead{h*24}'
            data=build(sites,h,delay)
            scores,fit=run_one(data,h,delay)
            report['results'][k]=scores
            models[k]=fit
            print(k,len(sites),[(key,a['change']['target_events'],a['change']['true_alerts'],a['change']['false_alerts'],
                     a['change']['unverified_alerts'],a['change']['missed'],a['change']['brier'])for key,a in scores.items()])
    save('OC3-research-weights',models)
    (DATA/'AlgaDoc-OC3-alerts.json').write_text(json.dumps(report,allow_nan=False,indent=1))
if __name__=='__main__':run()
