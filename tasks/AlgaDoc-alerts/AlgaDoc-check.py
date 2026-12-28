"""Independent as-of audit. Reconstruct all held-out forecasts using calendar dictionaries."""
import csv
import hashlib
import io
import json
from pathlib import Path
import runpy
import numpy as np
from scipy.special import expit
from scipy.stats import rankdata

HERE=Path(__file__).resolve().parent
src=HERE/'AlgaDoc-replay.py'
M=runpy.run_path(str(src))
day=M['day']
first=day('2023-01-01')
stop=day('2025-01-01')
base=day('2017-01-01')


def check(x,key):
    if not x:raise ValueError(key)


def replay(d,h,gap,x,cut):
    # Only individual daily lookups up to the admission time. No interpolation.
    values={int(t):(v/cut,sd/cut) for t,v,sd in x}
    outcomes=np.array([values.get(t,(-1,))[0]for t in range(first,stop)])
    today=outcomes[h:]
    prev=outcomes[h-1:-1]
    event=np.where((today<0)|(prev<0),-1,((today>1)&(prev<=1)).astype(int))
    dates=d-gap
    level=np.full(stop,-1.)
    dispersion=np.zeros(stop)
    for t,(val,s)in values.items():level[t]=val;dispersion[t]=s
    a=level[dates[:,None]-np.arange(30)]
    known=a>=0
    last=known.argmax(axis=1)
    fresh=known[:,:11].any(axis=1)
    stone=np.arange(len(d))
    newest=a[stone,last]
    allowed=fresh&(newest<=1)
    inputday=dates-last
    history=known.copy()
    history[stone,last]=False
    prior=history.argmax(axis=1)
    rate=np.divide(newest-a[stone,prior],prior-last,out=np.zeros(len(d)),where=history.any(axis=1))
    n=known.sum(axis=1)
    ht=np.zeros((366,4))
    for t,(v,_) in values.items():
        if t>=base:continue
        before=values.get(t-1)
        bucket=int((t+1)%365.2425)
        ht[bucket]+=[int(bool(before) and before[0]<=1 and v>1),int(bool(before)),int(v>1),1]
    mid=((d+h+1)%365.2425).astype(int)
    season=np.zeros((len(d),4))
    for offset in (-365.2425,0,365.2425):
        season+=(np.abs(mid[:,None]+offset-np.arange(366))<=28)@ht
    hits,pairs,high,count=season.T
    f=np.column_stack(((hits+1)/(20+pairs),(high+2)/(10+count),np.log1p(pairs),np.log1p(count),
        newest.clip(0,4),last,dispersion[inputday].clip(0,4),rate.clip(-2,2),~history.any(axis=1),
        a.clip(0,4).sum(axis=1)/np.maximum(n,1),(a>1).sum(axis=1)/np.maximum(n,1),np.log1p(n)))
    return event,allowed,f.astype('f4').astype(float)


def main():
    report=json.loads((HERE/'AlgaDoc-replay.json').read_bytes())
    check(report['script_sha256']==hashlib.sha256(src.read_bytes()).hexdigest(),'training script changed')
    inputs=M['data']()
    check(M['DIGESTS']==report['source_sha256'],'inputs')
    cases=[]
    for run in report['runs']:
        h=run['lead_days'];gap=run['assumed_latency_days']
        d=np.arange(first,stop-h)
        tested=run['geography']
        parts=[]
        for k,(x,p80,block,hld)in inputs.items():
            if not hld:continue
            event,ok,f=replay(d,h,gap,x,p80)
            parts.append((event,ok,f))
        y,mask,x=[np.concatenate(v)for v in zip(*parts)]
        check((int((y==1).sum()),len(y),int(mask.sum()))==(tested['observed_onsets'],tested['issue_days'],tested['eligible']),'denominator')
        known=mask&(y>=0)
        for name,model in run['models'].items():
            w=model['weights']
            p=expit((x[:,:len(w)]*w).sum(axis=1)+model['intercept'])
            alert=mask&(p>model['threshold'])
            r=tested['methods'][name]
            for key,res in [('alerts',alert),('detected',alert&(y==1)),('false_alerts',alert&(y==0)),
                            ('missed',~alert&(y==1)),('unverified',alert&(y<0))]:
                check(int(res.sum())==r[key],key)
            truth=y[known]
            pop=truth.sum()
            check(abs(float(np.mean((p[known]-truth)**2))-r['brier'])<1e-10,'brier')
            auc=(rankdata(p[known])@truth-pop*(pop+1)/2)/(pop*(len(truth)-pop))
            check(abs(auc-r['auc'])<1e-10,'auc')
        cases.append(dict(lag=gap,h=h,held_lakes=len(parts),issue_days=len(y),eligible=int(mask.sum()),verified=int(known.sum())))
    (HERE/'AlgaDoc-check.json').write_text(json.dumps(cases,indent=1)+'\n')
    print('Checked all three model variants across',sum(v['issue_days']for v in cases),'held lake/dates including abstentions and missing outcomes.')


if __name__=='__main__':main()
