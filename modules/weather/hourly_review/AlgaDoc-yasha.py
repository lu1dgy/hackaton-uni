"""Station-held-out replay of new sustained phycocyanin fluorescence elevations."""
import argparse
import csv
import itertools
import datetime as dt
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.special import expit
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score,roc_auc_score
from sklearn.preprocessing import StandardScaler

HERE=Path(__file__).resolve().parent
SOURCE=HERE.parent/'AlgaDoc-optical'/'AlgaDoc-hourly'/'AlgaDoc-release'
T0=dt.datetime(2023,1,1,tzinfo=dt.timezone.utc)
END=dt.datetime(2026,12,28,tzinfo=dt.timezone.utc)
N=int((END-T0).total_seconds()/3600)
W=6
COLUMNS=['hour_sin','hour_cos','annual_sin','annual_cos','semiannual_sin','semiannual_cos',
         'last','change_3h','change_12h','change_23h','mean_6h','mean_24h','sd_24h','above_24h']
METHODS={'calendar':W,'water':len(COLUMNS)}


def stamp(t):
    return (T0+dt.timedelta(hours=int(t))).strftime('%Y-%m-%dT%H:00Z')


def hour(dt0):
    return int((dt0-T0).total_seconds()/3600)


def jan(year):
    return hour(dt.datetime(year,1,1,tzinfo=dt.timezone.utc))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(extended=False):
    with (SOURCE/'AlgaDoc-sensors.csv').open(encoding='utf-8-sig')as f:
        sites={r['time_series_id']:r for r in csv.DictReader(f)}
    series={}
    with gzip.open(SOURCE/'AlgaDoc-hourly.csv.gz','rt',encoding='utf-8-sig')as f:
        def early_rows():
            filename=SOURCE.parent/'AlgaDoc-early.csv.gz'
            assert json.loads((SOURCE.parent/'AlgaDoc-early-audit.json').read_text())['sha256']==digest(filename)
            with gzip.open(filename,'rt',encoding='utf-8-sig') as g:
                yield from csv.DictReader(g)
        for r in itertools.chain(early_rows() if extended else (),csv.DictReader(f)):
            k=r['time_series_id']
            if k not in series:series[k]=np.full(N,np.nan)
            val=float(r['value'])
            ts=dt.datetime.fromisoformat(r['timestamp_utc'].replace('Z','+00:00'))
            if (ts.utcoffset()!=dt.timedelta(0) or ts.minute or ts.second or ts.microsecond or not T0<=ts<END
                    or r['unit']!='RFU' or r['approval_status']!='Approved' or r['qualifier'] or not np.isfinite(val)
                    or val<0 or r['parameter_code']!='32321' or sites[k]['station_id']!=r['station_id']
                    or np.isfinite(series[k][hour(ts)])):raise ValueError(k)
            series[k][hour(ts)]=val
    eligible={};station_info={}
    for k,v in series.items():
        for ref_year in range(T0.year,2024):
            start=jan(ref_year)
            ref=v[start:jan(ref_year+1)]
            months={stamp(i+start)[:7]for i in np.where(np.isfinite(ref))[0]}
            if np.isfinite(ref).sum()<720 or len(months)<3:continue
            med,threshold=np.nanpercentile(ref,[50,80])
            if threshold>med:break
        else:continue
        s=sites[k]
        eligible[k]=(v,threshold,med)
        station_info[k]=dict(station=s['station_id'],name=s['waterbody'],reference_year=ref_year,reference_hours=int(np.isfinite(ref).sum()),
                             p80=float(threshold),p50=float(med),depth=s['depth_m']or None,depth_note=s['depth_note'])
    return eligible,station_info


def table(series,year,h,lag):
    v,p80,p50=series
    d=np.arange(jan(year),min(jan(year+1),N)-h-7,6)
    cut=d-lag
    past=v[cut[:,None]-np.arange(24)]
    fresh=np.isfinite(past).all(axis=1)
    status=np.where(~fresh,1,np.where(past[:,0]>p80,2,0))
    target=d+h
    label=v[target[:,None]+np.arange(-6,8)]
    verified=np.isfinite(label).all(axis=1)
    offset=np.full(len(d),-1)
    for i in range(6):
        onset=(label[:,i:i+6]<=p80).all(axis=1)&(label[:,i+6:i+9]>p80).all(axis=1)
        if (verified&onset&(offset>=0)).any():raise AssertionError('overlapping onsets')
        offset[verified&onset]=i
    y=np.where(verified,offset>=0,-1)
    # Normalise per instrument by the frozen local reference scale only.
    a=np.clip((past-p50)/(p80-p50),-5,5)
    phi=(target+2.5)*2*np.pi/24
    ann=phi/365.2425
    x=np.column_stack([np.sin(phi),np.cos(phi),np.sin(ann),np.cos(ann),np.sin(2*ann),np.cos(2*ann),
         a[:,0],a[:,0]-a[:,3],a[:,0]-a[:,12],a[:,0]-a[:,23],a[:,:6].mean(axis=1),a.mean(axis=1),
         a.std(axis=1),(past>p80).mean(axis=1)])
    return np.column_stack((d,status,y,offset,x))


def train(pool,info):
    good={k:r[(r[:,1]==0)&(r[:,2]>=0)] for k,r in pool.items()}
    m=np.vstack(list(good.values()))
    stations=sorted({info[k]['station']for k,z in good.items()if len(z)})
    y=m[:,2]
    out=dict(labels=len(m),events=int(y.sum()),stations=stations)
    if y.sum()<20 or len(stations)<2:return out
    dev=np.vstack([r[r[:,1]==0]for r in pool.values()])
    out['models']={}
    for name,n in METHODS.items():
        x=m[:,4:4+n]
        scaler=StandardScaler().fit(x)
        model=LogisticRegression(C=.1,max_iter=500,tol=1e-8).fit(scaler.transform(x),y)
        if model.n_iter_[0]>=500:raise ValueError('convergence')
        w=model.coef_[0]/scaler.scale_
        b=float(model.intercept_[0]-w@scaler.mean_)
        pred=expit(dev[:,4:4+n]@w+b)
        if not np.allclose(pred,model.predict_proba(scaler.transform(dev[:,4:4+n]))[:,1],atol=1e-10,rtol=0):
            raise ValueError('weight parity')
        out['models'][name]=dict(coefficients=w.tolist(),intercept=b,threshold=float(np.quantile(pred,.95 if name=='water' else .9)))
    return out


def rate(a,b):
    return float(a/b) if b else None


def score(t,h):
    d,status,y,offset,mark,p=t.T
    eligible=status==0
    known=y>=0
    use=eligible&known
    called=mark==1
    new=y==1
    positive=called&new
    false=called&(y==0)
    a=int(positive.sum());b=int(false.sum());n=int(new.sum())
    delta=offset[positive]+h
    res=dict(decisions=len(d),eligible=int(eligible.sum()),scored=int(use.sum()),observable=int(known.sum()),
        events=n,detected=a,missed=n-a,missed_gap=int(((status==1)&new).sum()),missed_high=int(((status==2)&new).sum()),
        missed_low_score=int((eligible&~called&new).sum()),alerts=int(called.sum()),false_alerts=b,
        unverified=int((called&~known).sum()),precision=rate(a,a+b),recall=rate(a,n),
        lead_h_histogram={str(hr):int((delta==hr).sum())for hr in range(h,h+6)},
        median_hours=float(np.median(delta)) if a else None,
        brier=float(np.mean((p[use]-y[use])**2))if use.any()else None,
        ap=float(average_precision_score(y[use],p[use])) if np.any(new&use) else None,
        auc=float(roc_auc_score(y[use],p[use])) if use.any() and np.ptp(y[use])>0 else None)
    if res['alerts']!=a+b+res['unverified'] or res['missed']!=sum(res[k] for k in ('missed_gap','missed_high','missed_low_score')):
        raise ValueError('accounting')
    return res


def main():
    global T0,N
    parser=argparse.ArgumentParser()
    parser.add_argument('--extended',action='store_true')
    extended=parser.parse_args().extended
    if extended:
        T0=T0.replace(year=2018)
        N=hour(END)
    series,info=read(extended)
    stats={'schema':'AlgaDoc-sensor-test/1','sensors':info,'input_sha256':{k:digest(SOURCE/k)for k in ('AlgaDoc-hourly.csv.gz','AlgaDoc-sensors.csv')},
        'script_sha256':digest(Path(__file__)),'columns':COLUMNS,'records':[],'live':False,'outcome':'Sustained phycocyanin fluorescence crossing, USGS 32321'}
    stats['extended']=extended
    if extended:
        stats['input_sha256']['AlgaDoc-early.csv.gz']=digest(SOURCE.parent/'AlgaDoc-early.csv.gz')
    print('Reference',[(v['name'],v['reference_year'])for v in info.values()])
    for lag in (1,6):
        for h in (24,48,72):
            pool={k:np.vstack([table(s,y,h,lag)for y in range(info[k]['reference_year']+1,2025)])
                  for k,s in series.items()}
            fits={}
            for k in series:
                held=info[k]
                fits[k]=train({j:r for j,r in pool.items()if info[j]['station']!=held['station']and info[j]['name']!=held['name']},info)
                if held['station']in fits[k]['stations']:raise AssertionError('station leakage')
            cohort=dict(lag=lag,lead=h,fits=fits,years={})
            for year in (2025,2026):
                by_method={name:[]for name in METHODS}
                per_site={}
                excluded_events=0
                for k,s in series.items():
                    if not np.isfinite(s[0][jan(year):min(N,jan(year+1))]).any():continue
                    r=table(s,year,h,lag)
                    if 'models'not in fits[k]:
                        n=int((r[:,2]==1).sum())
                        excluded_events+=n
                        per_site[k]=dict(status='insufficient_training',events=n,observable=int((r[:,2]>=0).sum()))
                        continue
                    per_site[k]={}
                    for name,n in METHODS.items():
                        m=fits[k]['models'][name]
                        p=expit(r[:,4:4+n]@m['coefficients']+m['intercept'])
                        mark=(p>m['threshold'])&(r[:,1]==0)
                        values=np.column_stack((r[:,:4],mark,p))
                        per_site[k][name]=score(values,h)
                        by_method[name].append(values)
                combined={k:score(np.vstack(v),h)for k,v in by_method.items()if v}
                for summary in combined.values():
                    total=summary['events']+excluded_events
                    summary.update(all_events=total,total_missed=total-summary['detected'],
                                   total_recall=rate(summary['detected'],total))
                cohort['years'][year]=dict(sites=per_site,combined=combined,events_outside_model=excluded_events)
                if combined:
                    v=combined['water'];b=combined['calendar']
                    print(year,lag,h,len(per_site),excluded_events,v['events'],v['detected'],v['missed'],v['false_alerts'],v['unverified'],v['median_hours'],
                          'calendar detected',b['detected'],'Brier',round(b['brier'],5),round(v['brier'],5))
            stats['records'].append(cohort)
    (HERE/('AlgaDoc-yasha.json' if extended else 'AlgaDoc-hourly.json')).write_text(json.dumps(stats,allow_nan=False,indent=1)+'\n')


if __name__=='__main__':main()
