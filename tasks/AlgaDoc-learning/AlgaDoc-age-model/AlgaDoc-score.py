"""AlgaDoc. Locked forecast rows, joined only here to observed same-product outcomes."""
from pathlib import Path
import runpy
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-data.py'))).items() if not k.startswith('__')})
from sklearn.metrics import roc_auc_score
from functools import lru_cache
B=2000
SEED=28122026
def div(v,n):return float(v/n) if n else None
def mean(v):return float(np.mean(v)) if len(v) else None
def auc(y,p):return float(roc_auc_score(y,p)) if 0<y.sum()<len(y) else None
def subtract(x,y):return x-y if x is not None and y is not None else None
def per_lake_auc(ids,y,p):
    if not len(y):return 0,None
    _,j=np.unique(ids,return_inverse=True)
    val=np.rint(p*100000).astype('i8')
    group,ix,c=np.unique(j.astype('i8')*100001+val,return_inverse=True,return_counts=True)
    i=group//100001
    pos=np.bincount(ix,weights=y)
    neg=c-pos
    prior=np.r_[0,np.cumsum(np.bincount(i,weights=neg))[:-1]]
    num=np.bincount(i,weights=pos*(np.cumsum(neg)-prior[i]-.5*neg))
    den=np.bincount(i,weights=pos)*np.bincount(i,weights=neg)
    good=den>0
    return int(good.sum()),mean(num[good]/den[good])
@lru_cache(8)
def draws(m):
    return np.random.default_rng(SEED).multinomial(m,np.full(m,1/m),size=B).astype(float)
def pair_matrix(y,p,j,m):
    # Exact ties. Matrix rows are positive tiles and columns are negative tiles.
    ix=np.flatnonzero(y==1);ix=ix[np.argsort(p[ix])]
    loc=j[ix];scores=p[ix]
    K=np.zeros((m,m))
    neg=y==0
    for k in np.unique(j[neg]):
        values=np.sort(p[neg&(j==k)])
        wins=(np.searchsorted(values,scores,'left')+np.searchsorted(values,scores,'right'))*.5
        K[:,k]=np.bincount(loc,weights=wins,minlength=m)
    return K
def interval(v):
    if v is None or len(v)<.95*B:return [None,None]
    return np.percentile(v,[2.5,97.5]).tolist()
def errors(y,p0,p1,ids,tiles,boot):
    err0=(p0-y)**2;err1=(p1-y)**2
    gain=err0-err1
    auc0,auc1=auc(y,p0),auc(y,p1)
    n,a0=per_lake_auc(ids,y,p0);n1,a1=per_lake_auc(ids,y,p1)
    assert n==n1
    _,idx,j=np.unique(ids,return_index=True,return_inverse=True)
    lake_mean=np.bincount(j,weights=gain)/np.bincount(j) if len(j)else np.array([])
    block,u=np.unique(tiles,return_inverse=True)
    m=len(block)
    assert not len(tiles) or np.array_equal(tiles[idx][j],tiles)
    tile_mean=np.bincount(u[idx],weights=lake_mean)/np.bincount(u[idx]) if m else np.array([])
    out=dict(rolling_p=mean(p0),candidate_p=mean(p1),rolling_brier=mean(err0),candidate_brier=mean(err1),
             gain_brier=mean(gain),rolling_auc=auc0,candidate_auc=auc1,gain_auc=subtract(auc1,auc0),
             equal_lake_gain=mean(lake_mean),equal_tile_gain=mean(tile_mean),
             lakes_improved=int((lake_mean>0).sum()),blocks_improved=int((tile_mean>0).sum()),
             both_class_ids=n,within_rolling_auc=a0,within_candidate_auc=a1)
    replicates={k:None for k in ('gain_brier','gain_auc','equal_tile_gain','rolling_brier','candidate_brier','rolling_auc','candidate_auc')}
    if boot and m>=10:
        W=draws(m)
        amount=W@np.bincount(u)
        replicates['rolling_brier']=(W@np.bincount(u,weights=err0))/amount
        replicates['candidate_brier']=(W@np.bincount(u,weights=err1))/amount
        replicates['gain_brier']=replicates['rolling_brier']-replicates['candidate_brier']
        replicates['equal_tile_gain']=(W@tile_mean)/m
        if auc0 is not None:
            bp=W@np.bincount(u,weights=y)
            den=bp*(amount-bp)
            for key,v,area in [('rolling_auc',p0,auc0),('candidate_auc',p1,auc1)]:
                mat=pair_matrix(y,v,u,m)
                assert abs(mat.sum()/y.sum()/(len(y)-y.sum())-area)<1e-12
                num=np.sum((W@mat)*W,axis=1)
                replicates[key]=num[den>0]/den[den>0]
            replicates['gain_auc']=replicates['candidate_auc']-replicates['rolling_auc']
    for k,values in replicates.items():out[k+'_lo'],out[k+'_hi']=interval(values)
    return out
def score(pred,actual,scheme,h,split,slice_name,min_days,include=None,boot=False):
    if include is None:include=np.ones(pred.shape,bool)
    ok=pred.ok&include
    keep=ok&(actual.n>=min_days)
    assert np.all(actual.event[keep]>=0)
    b=pred[keep];y=actual.event[keep].astype(float)
    assert np.all(np.isfinite(b.rolling)) and np.all(np.isfinite(b.probability))
    valid=int(ok.sum())
    first=dict(history=scheme,lead=h,split=split,period=slice_name,min_days=min_days,expected=int(include.sum()),
               forecast=valid,forecast_ids=len(np.unique(pred.id[ok])),target_absent=int((ok&(actual.n==0)).sum()),
               insufficient_days=int((ok&(actual.n>0)&(actual.n<min_days)).sum()),verified=len(y),
               verified_share=div(len(y),valid),ids=len(np.unique(b.id)),blocks=len(np.unique(b.tile)),issues=len(np.unique(b.issue)),
               positives=int(y.sum()),rate=mean(y),age_median=float(np.median(b.age))if len(b)else None)
    assert valid==first['target_absent']+first['insufficient_days']+len(y)
    return {**first,**errors(y,b.rolling,b.probability,b.id,b.tile,boot)}
def phase(d):return (np.asarray(d)+1)%365.2425
def period_masks(t,h):
    d_j=lambda arr:np.array([date(d).month in (12,1) for d in arr])
    return dict(all=np.ones(len(t),bool),year2021=t<day('2022-01-01'),year2022=t>=day('2022-01-01'),
                issue_decjan=d_j(t),target_decjan=d_j(t+h+3),
                issue_phase28=np.abs((phase(t)-phase(today)+182.62125)%365.2425-182.62125)<=28)
def check_pair(a,p,h,scheme):
    for k in ('id','issue','lead','tile','held','ok'):
        assert np.array_equal(p[k],a[k]),(h,scheme,k)
    assert np.array_equal(p.p80,a.p80,equal_nan=True)
    assert np.array_equal(p.nref,a.support)
    assert np.array_equal(a['age_'+scheme][p.ok],p.age[p.ok])
    assert np.array_equal(a['p_'+scheme],p.rolling,equal_nan=True)
    assert not set(p.tile[p.held])&set(p.tile[~p.held])
    assert np.all(p.issue==np.r_[dates(h),anniversary])
def reports(a,p,h,scheme):
    check_pair(a,p,h,scheme)
    t=dates(h)
    by=period_masks(t,h)
    mask=dict(all=np.ones(len(ids),bool),time=~p.held[:,0],geo=p.held[:,0],live_ids=a.current[:,0])
    for group,sel in mask.items():
        v=p[sel];q=a[sel]
        for md in ([2,1,3] if scheme=='d1458' else [2]):
            for label,m in by.items():
                boot=md==2 and (scheme=='d1458' or label=='all') and group!='live_ids'
                yield score(v[:,:-1][:,m],q[:,:-1][:,m],scheme,h,group,label,md,boot=boot)
            yield score(v[:,-1],q[:,-1],scheme,h,group,'dec28',md,boot=md==2 and scheme=='d1458')
        if scheme=='d1458':
            left=np.flatnonzero(np.isin(t+364,t)&(t<day('2022-01-01')))
            right=np.searchsorted(t,t[left]+364)
            assert np.all(t[right]-t[left]==364) and np.all(t[right]>=day('2022-01-01'))
            paired=v.ok[:,left]&v.ok[:,right]&(q.n[:,left]>=2)&(q.n[:,right]>=2)
            for yr,cols in [(2021,left),(2022,right)]:
                yield score(v[:,cols],q[:,cols],scheme,h,group,'paired'+str(yr),2,include=paired,boot=group!='live_ids')
def calibration(a,p,h):
    for group,m in [('time',~p.held[:,:-1]),('geo',p.held[:,:-1])]:
        keep=m&p.ok[:,:-1]&(a.n[:,:-1]>=2)
        b=p[:,:-1][keep]
        y=a.event[:,:-1][keep]
        for model,values in [('rolling',b.rolling),('candidate',b.probability)]:
            bins=np.minimum(9,(values*10).astype(int))
            for j in range(10):
                z=bins==j
                yield dict(lead=h,split=group,model=model,lower=j/10,upper=(j+1)/10,n=int(z.sum()),ids=len(np.unique(b.id[z])),
                           observed=mean(y[z]),probability=mean(values[z]),positives=int(y[z].sum()))
def data_profile(a,p,h):
    # Compare the observed support, without evaluating the candidate on live outcomes.
    current={int(r['hydrolakes']):r for r in csvrows(ev/'AlgaDoc-current.csv') if r['product']=='Lakes_cci' and int(r['lead'])==h}
    assert set(current)==set(a.id[a.current[:,0],0])
    assert today-GAP==day('2022-12-31')
    calc=source('candidate')['estimate']
    for j in np.flatnonzero(a.current[:,0]):
        i=ids[j];r=current[i]
        s=calc(read(i,today-GAP),today,h,product='Lakes_cci')
        assert s is not None and s['rolling']==float(r['probability']) and s['age']==int(r['age_days'])
        b=p[j,:-1][a.ok[j,:-1]&(a.n[j,:-1]>=2)]
        mx=float(b.season_weight.max()) if len(b) else None
        yield dict(lead=h,hydrolakes=i,tile=spatial(i)[0],held=int(spatial(i)[1]),age=s['age'],nref=s['nref'],
                   season_weight=s['season_weight'],new_days=s['season_days'],verified_history=len(b),
                   max_verified_weight=mx,above_observed=int(s['season_weight']>mx+1e-5) if mx is not None else None)
def gate(rows,h):
    m={(r['split'],r['period'],r['min_days']):r for r in rows if r['history']=='d1458' and r['lead']==h}
    reasons=[]
    for group in ('time','geo'):
        for label in ('all','issue_decjan','issue_phase28'):
            k=m[group,label,2];one=m[group,label,1]
            if k['ids']<15:reasons.append(group+'_'+label+'_ids')
            if k['gain_brier'] is None or k['gain_brier']<=0:reasons.append(group+'_'+label+'_brier')
            if k['gain_auc'] is None or k['gain_auc']<0:reasons.append(group+'_'+label+'_auc')
            if one['gain_brier'] is None or one['gain_brier']<0:reasons.append(group+'_'+label+'_one_or_more_brier')
        for yr in ('year2021','year2022'):
            if (m[group,yr,2]['gain_brier']or 0)<=0:reasons.append(group+'_'+yr+'_brier')
    for test in ('gain_brier_lo','gain_auc_lo','equal_tile_gain_lo'):
        if (m['geo','all',2][test]or 0)<=0:reasons.append('geo_'+test)
    return dict(lead=h,retrospective_pass=not reasons,reasons=reasons,enabled=False,
                unavailable=['independent_development_before_2021','prospective_outcomes_after_product_release'])
def run():
    locked();check_prior()
    stamp=json.loads(file('prediction-manifest.json').read_text())
    assert stamp['seal']==sha(file('seal.json')) and stamp['sha256']==sha(file('predictions.npz'))
    rows=[];reliability=[];profile=[]
    with np.load(ev/'AlgaDoc-calendar.npz',allow_pickle=False) as real,np.load(file('predictions.npz'),allow_pickle=False) as pred:
        for h in (14,30):
            a=real['CCI'+str(h)].view(np.recarray)
            for scheme in ('d1458','fixed'):
                p=pred[scheme+'_'+str(h)].view(np.recarray)
                rows.extend(reports(a,p,h,scheme))
                if scheme=='d1458':
                    reliability.extend(calibration(a,p,h))
                    profile.extend(data_profile(a,p,h))
                print('Scored',h,scheme,len(rows),flush=True)
    table('metrics',rows);table('calibration',reliability);table('support',profile)
    checks=[gate(rows,h) for h in (14,30)]
    write('decision',dict(enabled=False,protocol=stamp['seal'],outcome=checks,training_rows=0,development_rows=0,
          product='Lakes_cci',years=[2021,2022],gap=GAP,event='Local daily P80 2002-2016 exceeded by median of observed target-week daily means'))
    print(checks)
if __name__=='__main__':run()
