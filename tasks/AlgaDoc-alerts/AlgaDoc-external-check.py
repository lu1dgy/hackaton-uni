"""AlgaDoc. Recompute every external event with day-indexed lookups and frozen weights."""
import hashlib, importlib, json, sys
from pathlib import Path
import numpy as np
from scipy.special import expit
from scipy.stats import rankdata
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
test=importlib.import_module('AlgaDoc-external')
audit=importlib.import_module('AlgaDoc-check')
sha=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()


def development(prior,h,gap):
    # Every eligible 2022 calibration date contributes. During training only
    # eligible dates with verifiable targets contribute. Build membership directly.
    groups=set()
    for k,(x,p80,block,held) in prior.items():
        if held or block in groups:continue
        days={int(t):v for t,v,sd in x}
        def included(i):
            for tt in range(i-gap,i-gap-11,-1):
                if tt in days:return days[tt]<=p80
            return False
        if any(included(i) for i in range(test.r.DEV,test.r.TEST-h)):
            groups.add(block)
        elif any(included(i) and i+h in days and i+h-1 in days for i in range(test.r.START,test.r.DEV-h)):
            groups.add(block)
    return groups


def check(group,h,gap,records,models,expected):
    d=np.arange(audit.first,audit.stop-h)
    assert len(records)==expected['calendar_lakes']
    parts=[audit.replay(d,h,gap,x,p80) for x,p80,block,held in records]
    y,ok,x=[np.concatenate(items) for items in zip(*parts)]
    assert (int((y==1).sum()),len(y),int(ok.sum()))==(expected['observed_onsets'],expected['issue_days'],expected['eligible'])
    known=ok&(y>=0)
    truth=y[known]
    n=truth.sum()
    for method,model in models.items():
        w=model['weights']
        p=expit((x[:,:len(w)]*w).sum(axis=1)+model['intercept'])
        call=ok&(p>model['threshold'])
        result=expected['methods'][method]
        for key,mask in [('alerts',call),('detected',call&(y==1)),('false_alerts',call&(y==0)),
                         ('missed',~call&(y==1)),('unverified',call&(y<0))]:
            assert int(mask.sum())==result[key],(group,h,gap,method,key)
        assert abs(float(np.mean((p[known]-truth)**2))-result['brier'])<1e-10
        auc=(rankdata(p[known])@truth-n*(n+1)/2)/(n*(len(truth)-n))
        assert abs(auc-result['auc'])<1e-10
    print('verified',group,h,gap,len(y),int(known.sum()),flush=True)
    return dict(group=group,horizon=h,delay=gap,lakes=len(records),issued=len(y),known=int(known.sum()))


def main():
    result=json.loads(test.outpath.read_bytes())
    prior,fresh,fit,base=test.fixed()
    assert all(result[k]==v for k,v in base.items())
    cases=[]
    for old,new in zip(fit['runs'],result['runs'],strict=True):
        h,gap=old['lead_days'],old['assumed_latency_days']
        assert h==new['lead_days'] and gap==new['assumed_latency_days']
        blocks=development(prior,h,gap)
        assert len(blocks)==new['development_cells']
        for label,known in [('unseen_cells',False),('known_cells',True)]:
            records=[a for a in fresh.values() if (a[2] in blocks)==known]
            cases.append(check(label,h,gap,records,old['models'],new[label]))
    report=dict(results_sha256=sha(test.outpath),check_sha256=sha(Path(__file__)),replay_sha256=sha(Path(audit.__file__)),cases=cases)
    (here/'AlgaDoc-external-check.json').write_text(json.dumps(report,indent=1)+'\n')


if __name__=='__main__':main()
