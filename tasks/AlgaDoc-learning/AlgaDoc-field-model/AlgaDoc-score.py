"""AlgaDoc matched evaluation on exact local sample dates. No fitting."""
from pathlib import Path
import runpy
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-core.py'))).items()if not k.startswith('__')})
BASE=('median','seasonal','last')
MODELS=BASE+('history','secchi','winner')
def unique(x):return len(np.unique(x))
def mean_by(x,key):
    _,j,n=np.unique(key,return_inverse=True,return_counts=True)
    return np.bincount(j,weights=x)/n
def samplekeys(a):
    k=a.station.astype(np.int64)*100000+a.issue
    assert unique(k)==len(k)
    return k
def join(groups,roster,code,h,lag,split):
    pred=roster[roster.north==(split=='geo')]
    keys=samplekeys(pred);order=keys.argsort();keys=keys[order]
    counts=Counter();rows=[];lab=[]
    for k,g in groups.items():
        if k[0]!=code or g['split']!=split:continue
        counts['roster_stations']+=1
        d=g['water'][:,0].astype(int)
        for j,t in enumerate(d):
            start,end=bounds('test')
            if t<start or t>end:continue
            counts['observed_days']+=1
            issue=t-h
            if issue<start:
                counts['before_first_horizon']+=1
                continue
            n=d.searchsorted(issue-lag,side='right')
            if n<3:counts['too_few']+=1;continue
            if d[n-1]-d[0]<60:counts['span_short']+=1;continue
            delta=t-d[:n]
            if not np.any((delta>180)&(np.abs(delta-np.rint(delta/365.2425)*365.2425)<=60)):
                counts['no_season']+=1;continue
            key=g['station']*100000+issue
            r=keys.searchsorted(key)
            assert r<len(keys) and keys[r]==key
            a=pred[order[r]]
            assert a.lake==k[1] and a.latest==d[n-1] and a.n==n
            counts['scored']+=1
            following=d.searchsorted(issue)==j
            known=g['water'][:n,2].max()<issue
            if a.diskday>=0:
                known=known and g['disk'][g['disk'][:,0]<=a.diskday,2].max()<issue
            counts['first_from_issue']+=int(following)
            counts['confirmed']+=int(known)
            rows.append(order[r]);lab.append((g['water'][j,1],following,known,g['water'][j,3]))
    assert counts['observed_days']==sum(counts[i]for i in ('before_first_horizon','too_few','span_short','no_season','scored'))
    tag=[('observed','f8'),('is_next','?'),('confirmed','?'),('reps','i2')]
    a=np.empty(len(rows),dtype=pred.dtype.descr+tag).view(np.recarray)
    for k in pred.dtype.names:a[k]=pred[k][rows]
    for k,v in zip(tag,zip(*lab)):a[k[0]]=v
    assert len(a)>0 and np.all(a.observed>0)
    cov=dict(method=code,lead=h,split=split,lag=lag,days=len(grid('test',h)),forecasts=len(pred),forecast_stations=unique(pred.station),
        forecast_lakes=unique(pred.lake),forecast_dates=unique(pred.issue),available_fraction=len(pred)/(counts['roster_stations']*len(grid('test',h))),
        score_fraction=len(a)/len(pred),target_fraction=len(a)/(counts['observed_days']-counts['before_first_horizon']))
    for k in ('roster_stations','observed_days','before_first_horizon','too_few','span_short','no_season','scored','first_from_issue','confirmed'):
        cov[k]=counts[k]
    return a,cov
def bootstrap(a):
    # Collapse paired residuals to stations and keep each station intact within its lake/block.
    _,ix=np.unique(a.station,return_index=True)
    res=[]
    for key in ('lake','block'):
        _,i,n=np.unique(a[key][ix],return_inverse=True,return_counts=True)
        N=len(n)
        if N<10:res.append(None);continue
        w=np.random.default_rng(28122026).multinomial(N,np.full(N,1/N),size=2000)
        res.append(w[:,i]/(w@n)[:,None])
    return res
def paired(a,head,arms):
    intervals=bootstrap(a)
    comparisons=[(b,'winner')for b in BASE]+[('history','secchi')]
    results=[]
    for b,m in comparisons:
        if b not in arms or m not in arms:continue
        x=arms[b]-arms[m]
        v=mean_by(x,a.station)
        row=dict(**head,baseline=b,candidate=m,gain=float(v.mean()),stations_better=int((v>0).sum()),stations_tied=int((v==0).sum()))
        for key,W in zip(('lake','block'),intervals):
            lo,hi=np.percentile(W@v,[2.5,97.5])if W is not None else (None,None)
            row[key+'_low']=lo;row[key+'_high']=hi
        results.append(row)
    return results
def metrics(a,code,h,split,subset,win,seen):
    head=dict(method=code,lead=h,split=split,subset=subset,chosen=win,n=len(a),stations=unique(a.station),
           lakes=unique(a.lake),blocks=unique(a.block),days=unique(a.issue),seen_stations=len(set(a.station)&seen),
           first_issue=iso(min(a.issue)),last_issue=iso(max(a.issue)),first_target=iso(min(a.issue)+h),last_target=iso(max(a.issue)+h),
           disk_n=int((a.diskday>=0).sum()),median_age=float(np.median(a.issue-a.latest)))
    scores=[];errors={}
    for arm in MODELS:
        pred=a[arm]
        if not np.isfinite(pred).all():continue
        assert (pred>0).all()
        err=np.abs(np.log(pred/a.observed));errors[arm]=err
        raw=pred-a.observed
        scores.append(dict(**head,arm=arm,station_mae_log=mean_by(err,a.station).mean(),mae_log=err.mean(),
                           lake_mae_log=mean_by(err,a.lake).mean(),mae_ug_l=abs(raw).mean(),
                           rmse_ug_l=np.sqrt((raw**2).mean()),median_abs_ug_l=np.median(abs(raw)),bias_ug_l=raw.mean()))
    return scores,paired(a,head,errors)
def local(a,code,h,split,group):
    for value in np.unique(a[group]):
        b=a[a[group]==value]
        z=dict(method=code,lead=h,split=split,group=value,lake=b.lake[0] if group=='station'else '',
               block=b.block[0],n=len(b),stations=unique(b.station),lakes=unique(b.lake),days=unique(b.issue),
               first=iso(min(b.issue)+h),last=iso(max(b.issue)+h),first_from_issue=b.is_next.sum(),disk_n=(b.diskday>=0).sum())
        for arm in MODELS:
            z[arm+'_log']=mean_by(abs(np.log(b[arm]/b.observed)),b.station).mean()
            z[arm+'_ug_l']=abs(b[arm]-b.observed).mean()
        yield z
def decide(dev,score,deltas):
    why=[]
    dm={k:mean_by(abs(np.log(dev[:,j]/dev[:,10])),dev[:,1]).mean()for k,j in zip(BASE+('winner',),(7,8,9,11))}
    if dm['winner']>=min(dm[k]for k in BASE):why.append('dev_log')
    if np.mean(abs(dev[:,11]-dev[:,10]))>min(np.mean(abs(dev[:,j]-dev[:,10]))for j in (7,8,9)):why.append('dev_raw')
    for split in ('time','geo'):
        for subset in ('exact','next'):
            z={r['arm']:r for r in score if r['split']==split and r['subset']==subset}
            if not z or z['winner']['station_mae_log']>=min(z[k]['station_mae_log']for k in BASE):
                why.append(split+'_'+subset+'_log')
            if subset!='exact':continue
            if z['winner']['stations']<15 or z['winner']['lakes']<10:why.append(split+'_support')
            if z['winner']['mae_ug_l']>min(z[k]['mae_ug_l']for k in BASE):why.append(split+'_raw')
            ci=[r['lake_low']for r in deltas if r['split']==split and r['subset']==subset and r['candidate']=='winner']
            if len(ci)!=3 or any(v is None or v<=0 for v in ci):why.append(split+'_lake_interval')
    return dict(enabled=False,stable=not why,failed=why,confirmed_publication=False,dev_station_log=dm)
def run():
    predicted()
    groups=load(bounds('test')[1])
    fit=obj('weights')['models'];data=np.load(file('forecasts.npz'),allow_pickle=False)
    dev=np.load(file('development.npz'),allow_pickle=False)
    cover=[];all_metrics=[];all_gains=[];outputs={};local_rows={'station':[],'block':[]};decisions={}
    for code in METHODS:
        for h in (14,30):
            name=f'{code}_{h}'
            win=fit[name]['winner'];seen=set(dev[name+'_train'][:,1])
            scores=[];gains=[]
            for split in ('time','geo'):
                pairs=[]
                for lag in (14,30):
                    key=name+'_'+str(lag)
                    a,cov=join(groups,data[key].view(np.recarray),code,h,lag,split)
                    outputs[key+'_'+split]=a
                    cover.append(cov);pairs.append(a)
                a,b=pairs
                _,i,j=np.intersect1d(samplekeys(a),samplekeys(b),assume_unique=True,return_indices=True)
                assert np.array_equal(a.observed[i],b.observed[j]) and np.array_equal(a.is_next[i],b.is_next[j])
                for subset,q in [('exact',a),('next',a[a.is_next]),('with_secchi',a[a.diskday>=0]),('matched14',a[i]),('matched30',b[j])]:
                    if not len(q):continue
                    sc,gn=metrics(q,code,h,split,subset,win,seen)
                    scores.extend(sc);gains.extend(gn)
                    if subset=='exact':
                        print(name,split,len(q),unique(q.station),unique(q.lake),unique(q.block),int(q.is_next.sum()),[round(r['station_mae_log'],4)for r in sc])
                for k in local_rows:local_rows[k].extend(local(a,code,h,split,k))
            decisions[name]=decide(dev[name+'_dev'],scores,gains)
            all_metrics.extend(scores);all_gains.extend(gains)
    npz('pairs',**outputs)
    table('coverage',cover);table('metrics',all_metrics);table('gains',all_gains)
    for k,r in local_rows.items():table(k,r)
    write('decision',decisions)
    write('scored',dict(predicted=sha(file('predicted.json')),files={k:sha(file(k))for k in ('pairs.npz','coverage.csv','metrics.csv','gains.csv','station.csv','block.csv','decision.json')}))
if __name__=='__main__':run()
