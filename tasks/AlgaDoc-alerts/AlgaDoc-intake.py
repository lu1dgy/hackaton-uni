"""Counterfactual scheduling comparison on real, approved hourly RFU. No time-to-onset claims."""
import csv
import datetime as dt
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

ROOT=Path(__file__).resolve().parent
H=ROOT.parent/'AlgaDoc-optical'/'AlgaDoc-hourly'
PRIMARY='USGS-072632996'
UTC=dt.timezone.utc
T0=dt.datetime(2023,1,1,tzinfo=UTC)
END=dt.datetime(2026,12,28,tzinfo=UTC)
N=int((END-T0).total_seconds()/3600)
HOUR=dt.timedelta(hours=1)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def stamp(h):
    return T0+int(h)*HOUR


def utc(h):
    return stamp(h).isoformat().replace('+00:00','Z')


def index(t):
    d=(t-T0).total_seconds()
    assert d%3600==0 and t.tzinfo is not None
    return int(d/3600)


def year(y):
    return index(dt.datetime(y,1,1,tzinfo=UTC))


def read():
    path=H/'AlgaDoc-intake.csv.gz'
    meta=json.loads((H/'AlgaDoc-intake.json').read_text())
    assert sha(path)==meta['sha256'] and meta['parameter']=='32315' and meta['unit']=='RFU'
    data={k:np.full(N,np.nan)for k in meta['series']}
    with gzip.open(path,'rt') as f:
        for r in csv.DictReader(f):
            instant=dt.datetime.fromisoformat(r['utc'])
            i=index(instant)
            a=data[r['series']]
            assert 0<=i<N and np.isnan(a[i]) and instant<=dt.datetime.fromisoformat(r['modified_utc'])<=END
            a[i]=float(r['rfu'])
            assert np.isfinite(a[i]) and a[i]>=0
    assert sum(np.isfinite(v).sum()for v in data.values())==meta['valid']
    return data,meta


def detect(v,threshold,start):
    # Use only observations through hour t + 1. The next value is for verification only.
    cases=[]
    for t in np.flatnonzero(v>threshold):
        t=int(t)
        if t<max(6,start) or t+1>=len(v) or not (v[t+1]>threshold and (v[t-6:t]<=threshold).all()):continue
        third=v[t+2] if t+2<len(v) else np.nan
        status='unknown' if not np.isfinite(third) else ('confirmed' if third>threshold else 'false')
        cases.append((t,status))
    return cases


def compare(v,threshold,cases,zone,lag,shifts):
    rows=[]
    for t,status in cases:
        if status!='confirmed':continue
        delivered=t+1+lag
        routine=next(i for i in range(t+lag,t+lag+49) if stamp(i).astimezone(zone).hour in shifts)
        latest=routine-lag
        group='paired'
        for s in range(t,latest+1):
            if s>=len(v) or s+lag>=len(v) or not np.isfinite(v[s]):
                group='unknown'
                break
            if v[s]<=threshold:
                group='returned_below'
                break
        if delivered>=len(v):group='unknown'
        row=dict(start_utc=utc(t),review_request_utc=utc(delivered),scheduled_review_utc=utc(routine),
                 compared_sensor_time=utc(latest),outcome=group,signal_rfu=v[t:t+3].tolist(),
                 difference_hours=routine-delivered if group=='paired' else None)
        rows.append(row)
    delta=[r['difference_hours'] for r in rows if r['outcome']=='paired']
    values=Counter(r['outcome']for r in rows)
    summary=dict(pairs=len(delta),returned_below=values['returned_below'],unknown=values['unknown'],
        earlier=sum(t>0 for t in delta),tied=delta.count(0),later=sum(t<0 for t in delta),
        enough_for_two_hours=sum(t>=2 for t in delta),
        median_minutes=float(np.median(delta)*60) if delta else None,
        quartiles_minutes=np.percentile(np.array(delta)*60,[25,75]).tolist() if delta else None)
    assert summary['pairs']+summary['returned_below']+summary['unknown']==len(rows)
    return summary,rows


def evaluate(v,s):
    zone=ZoneInfo(s['timezone'])
    info=dict(**s,observed_hours=int(np.isfinite(v).sum()))
    for y in range(2023,2026):
        ref=v[year(y):year(y+1)]
        dates=np.flatnonzero(np.isfinite(ref))+year(y)
        if len(dates)<720 or len({stamp(t).month for t in dates})<3:continue
        med,q=np.nanpercentile(ref,[50,80])
        if q>med:break
    else:return dict(**info,status='insufficient_reference')
    begin=year(y+1)
    obs=np.flatnonzero(np.isfinite(v[begin:]))+begin
    info.update(reference=y,reference_hours=len(dates),p80=float(q),followup_hours=len(obs))
    if not len(obs):return dict(**info,status='no_follow_up')
    cases=detect(v,q,begin)
    totals=Counter(status for _,status in cases)
    info.update(status='evaluated',first=utc(obs[0]),last=utc(obs[-1]),eligible_calendar_hours=N-begin,
                requests=len(cases),confirmed=totals['confirmed'],false_requests=totals['false'],unverified=totals['unknown'])
    assert info['requests']==sum(totals.values())
    for lag in [1,6]:
        daily,events=compare(v,q,cases,zone,lag,{7})
        four,_=compare(v,q,cases,zone,lag,{1,7,13,19})
        schedules=[compare(v,q,cases,zone,lag,{k})[0]for k in range(24)]
        assert daily==schedules[7]
        info['lag_'+str(lag)]=dict(daily=daily,four=four,by_hour=schedules)
        if lag==1:info['events']=events
    return info


def run():
    values,meta=read()
    results={k:evaluate(v,meta['series'][k]) for k,v in values.items()}
    main,=[k for k,v in results.items()if v['station']==PRIMARY]
    doc=dict(schema=1,primary=main,parameter='32315',unit='RFU',input_sha256=meta['sha256'],
             code_sha256=sha(Path(__file__)),protocol_sha256=sha(ROOT/'AlgaDoc-intake-protocol.md'),
             assumption='Simulated schedule and delivery delay. Detection after a rise, not a forecast of onset.',
             sites=results)
    (ROOT/'AlgaDoc-intake.json').write_text(json.dumps(doc,indent=1,ensure_ascii=False,allow_nan=False)+'\n')
    for k,r in results.items():
        print(k[:6],r['name'],r['status'],r.get('reference'),r.get('followup_hours'),r.get('confirmed'),r.get('false_requests'),
            r.get('unverified'),r.get('lag_1',{}).get('daily',{}).get('pairs'),r.get('lag_1',{}).get('daily',{}).get('median_minutes'))


if __name__=='__main__':run()
