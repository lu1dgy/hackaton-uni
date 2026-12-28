"""Kinneret only. Predict a high *sample*, not toxicity or bloom onset."""
import csv
import json
import hashlib
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

import experiment as lab

HERE = Path(__file__).resolve().parent
ISSUE = date(2026, 12, 28)
CAP = .20
STATION_SHA = '522eac7f1a31acc0915cf7f01999731c7cd063c30e68d59c48fed7634be409af'


def station():
    path=HERE/'station.csv'
    if hashlib.sha256(path.read_bytes().replace(b'\r\n',b'\n')).hexdigest()!=STATION_SHA:
        raise ValueError('Review new station source')
    observations=[]
    with path.open(newline='') as f:
        for r in csv.DictReader(f):
            t=datetime.fromisoformat(r['observed_at'])
            available=datetime.fromisoformat(r['available_at'])
            v=float(r['ndci'])
            if (r['site_id']!='kinneret-tal-a' or r['reservoir_id']!='kinneret'
                or (float(r['lat']),float(r['lon']))!=(32.82058,35.58735)
                or int(r['total_pixels'])!=25 or not 20<=int(r['valid_pixels'])<=25
                or float(r['area_m2'])!=10000 or not -1<=v<=1 or available<t
                or t.tzinfo!=timezone.utc or available.tzinfo!=timezone.utc):
                raise ValueError('Invalid station record')
            observations.append((t,available,v))
    if len({t.date() for t,_,_ in observations})!=len(observations):
        raise ValueError('Expected one sample per day')
    return sorted(observations)


def optical(obs,day,simulated=False):
    cutoff=datetime.combine(day,datetime.min.time(),timezone.utc)
    past=[(t.date(),v) for t,a,v in obs if t<cutoff and
          ((t+timedelta(days=2) if simulated else a)<=cutoff)]
    if not past or (day-past[-1][0]).days>21:
        return None
    latest,value=past[-1]
    prev=[v for t,v in past if 0<(latest-t).days<=45]
    if len(prev)<2:
        return None
    reference=float(np.median(prev))
    return dict(day=str(latest),ndci=value,prior_days=len(prev),prior_median=reference,
                delta=round(value-reference,8),flag=value-reference>=.05)


def assessment(y,flag):
    y=np.asarray(y,bool)
    f=np.asarray(flag,bool)
    tp=int(sum(y&f))
    fp=int(sum(~y&f))
    fn=int(sum(y&~f))
    tn=int(sum(~y&~f))
    return dict(n=len(y),events=tp+fn,hits=tp,false_alerts=fp,misses=fn,correct_negatives=tn,
                recall=tp/(tp+fn) if tp+fn else None,precision=tp/(tp+fp) if tp+fp else None,
                f2=5*tp/max(1,5*tp+4*fn+fp))


def choose(y,score):
    # Cap imposed on validation only. No knowledge of future rankings at inference.
    cuts=[float(x) for x in np.unique(score) if np.mean(score>=x)<=CAP]+[1.01]
    def key(c):
        a=assessment(y,score>=c)
        return a['f2'],-a['false_alerts'],c
    return max(cuts,key=key)


def scores(train,other,groups,limit):
    y=np.array([r[3]>limit for r in train])
    # Beta-smoothed monthly event rate.
    def rate(m):
        same=y[[r[1].month==m for r in train]]
        return (same.sum()+1)/(len(same)+10)
    result={'month':np.array([rate(r[1].month) for r in other])}
    simple=['season_sin','season_cos','microcystis_last','microcystis_age_days',
            'water_temperature_last','air_temp_c_168h','wind_m_s_168h','precip_mm_168h','shortwave_w_m2_168h']
    for name,cols in [('logistic',simple),*[(k,groups[k]) for k in lab.GROUPS]]:
        def matrix(rows):
            return np.array([[r[4][k] for k in cols] for r in rows])
        estimator=(LogisticRegression(C=.1,max_iter=1500) if name=='logistic' else
                   ExtraTreesClassifier(n_estimators=300,min_samples_leaf=6,max_depth=8,
                                        random_state=1414,n_jobs=1))
        model=make_pipeline(SimpleImputer(strategy='median',add_indicator=True),StandardScaler(),estimator)
        model.fit(matrix(train),y)
        result[name]=model.predict_proba(matrix(other))[:,1]
    return result


def evaluate(rows,groups,obs):
    train,val=lab.partition(rows,'validation')
    _,test=lab.partition(rows,'historical_test')
    limit=float(np.quantile([r[3] for r in train],.9))
    yv=np.array([r[3]>limit for r in val])
    yt=np.array([r[3]>limit for r in test])
    raw=scores(train,val+test,groups,limit)
    report=dict(target_above=limit,train_n=len(train),train_positives=sum(int(r[3]>limit) for r in train),
                validation_alert_cap=CAP,models={},station_sha256=STATION_SHA)
    for k,values in raw.items():
        dev,hold=values[:len(val)],values[len(val):]
        cut=choose(yv,dev)
        report['models'][k]=dict(cut=cut,validation=assessment(yv,dev>=cut),
             historical_test=assessment(yt,hold>=cut),test_ap=float(average_precision_score(yt,hold)),
             test_auc=float(roc_auc_score(yt,hold)),test_brier=float(np.mean((hold-yt)**2)))
    def criterion(k):
        a=report['models'][k]['validation']
        return a['f2'],-a['false_alerts']
    report['best_ml']=max([k for k in raw if k!='month'],key=criterion)
    winner=max(raw,key=criterion)
    if winner!='month':
        raise ValueError('Review seasonal recommendation before changing the demo')
    months={}
    for m in range(1,13):
        vals=[r[3] for r in train if r[1].month==m]
        hits=sum(x>limit for x in vals)
        months[m]=dict(events=hits,n=len(vals),flag=(hits+1)/(len(vals)+10)>=report['models']['month']['cut'])
    report['month_rule']=months
    report['selected']=winner
    cut=report['models'][winner]['cut']
    examples=[]
    for r,score in zip(test,raw[winner][len(val):],strict=True):
        s=optical(obs,r[0],True)
        examples.append(dict(cutoff=str(r[0]),target=str(r[1]),actual=r[3],high=r[3]>limit,
          score=round(float(score),9),alert=bool(score>=cut),simulated_ndci_day=s['day'] if s else None,
          simulated_ndci_delta=s['delta'] if s else None,simulated_optical_flag=s['flag'] if s else None))
    paired=[e for e in examples if e['simulated_optical_flag'] is not None]
    truth=[e['high'] for e in paired]
    report['overlap_with_assumed_48h_latency']={
        'biology':assessment(truth,[e['alert'] for e in paired]),
        'optical':assessment(truth,[e['simulated_optical_flag'] for e in paired]),
        'either':assessment(truth,[e['alert'] or e['simulated_optical_flag'] for e in paired]),
        'both':assessment(truth,[e['alert'] and e['simulated_optical_flag'] for e in paired])}
    report['verified_historical_pairs']=sum(optical(obs,r[0]) is not None for r in test)
    report['snapshot']=dict(issued=str(ISSUE),station=optical(obs,ISSUE),biomass=None)
    report['snapshot']['target']=str(ISSUE+timedelta(days=7))
    report['snapshot']['season']=months[(ISSUE+timedelta(days=7)).month]
    schedule=[]
    for r in lab.read('targets.csv'):
        if r['split']!='historical_test':
            continue
        d=date.fromisoformat(r['event_date'])
        flag=months[date.fromisoformat(r['target_date']).month]['flag']
        o=optical(obs,d,True)
        schedule.append((flag,o is not None and o['flag'],bool(r['target_t7'])))
    report['calendar']={'issues':len(schedule),'verified_samples':sum(a[2] for a in schedule),
                        'season_flags':sum(a[0] for a in schedule),
                        'season_flags_unverified':sum(a[0] and not a[2] for a in schedule),
                        'either_flags':sum(a[0] or a[1] for a in schedule),
                        'either_flags_unverified':sum((a[0] or a[1]) and not a[2] for a in schedule)}
    report['by_year']={}
    for year in range(2017,2021):
        part=[e for e in examples if e['cutoff'].startswith(str(year))]
        report['by_year'][str(year)]=assessment([e['high'] for e in part],[e['alert'] for e in part])
    return report,examples


def run(dest=HERE):
    rows,groups,_=lab.load()
    report,examples=evaluate(rows,groups,station())
    (dest/'warning.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    with (dest/'warning.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(examples[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(examples)
    return report


if __name__=='__main__':
    r=run()
    print(r['selected'],r['snapshot'])
    for k,m in r['models'].items():
        print(k,[(m[t]['hits'],m[t]['false_alerts']) for t in ('validation','historical_test')],m['test_ap'])
    print(r['overlap_with_assumed_48h_latency'])
