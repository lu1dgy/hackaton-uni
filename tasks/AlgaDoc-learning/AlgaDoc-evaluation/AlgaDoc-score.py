"""Score frozen AlgaDoc seasonal frequencies. No training. Stratified outputs, no pooled products."""
import runpy
from pathlib import Path
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-calendar.py'))).items() if not k.startswith('__')})
from sklearn.metrics import roc_auc_score
from functools import lru_cache
B=1000
def div(x,n):return float(x/n) if n else None
def score(y,p):return float(np.mean((p-y)**2)) if len(y) else None
def auc(y,p):return float(roc_auc_score(y,p)) if 0<y.sum()<len(y) else None
def interval(x):
    x=x[np.isfinite(x)]
    return np.percentile(x,[2.5,97.5]).tolist() if len(x)>=.95*B else [None,None]
def win_matrix(y,p,j,m):
    # K[a,b] counts positive vs negative concordances between tiles a,b (ties count half).
    pos=y==1
    ix=j[pos]
    v=p[pos]
    # Search sorted positives once per group of negatives.
    K=np.zeros((m,m))
    for g in np.unique(j[~pos]):
        r=np.sort(p[(j==g)&~pos])
        wins=(np.searchsorted(r,v,'left')+np.searchsorted(r,v,'right'))*.5
        K[:,g]=np.bincount(ix,weights=wins,minlength=m)
    return K
def within(i,y,p):
    # Group equal lake and score jointly, counting half of tied comparisons.
    if not len(i):return 0,None
    _,loc=np.unique(i,return_inverse=True)
    key=loc.astype('int64')*100001+np.rint(p*100000).astype('int64')
    vals,grp,cnt=np.unique(key,return_inverse=True,return_counts=True)
    lake=vals//100001
    plus=np.bincount(grp,weights=y);minus=cnt-plus
    offset=np.r_[0,np.cumsum(np.bincount(lake,weights=minus))[:-1]]
    hit=np.bincount(lake,weights=plus*(np.cumsum(minus)-minus*.5-offset[lake]))
    pairs=np.bincount(lake,weights=plus)*np.bincount(lake,weights=minus)
    good=pairs>0
    return int(good.sum()),float(np.mean(hit[good]/pairs[good])) if good.any() else None
@lru_cache(16)
def weights(m):
    return np.random.default_rng(28122026).multinomial(m,np.full(m,1/m),size=B).astype(float)
def bootstrap(y,p,ref,tile,do):
    fields={'auc_lo':None,'auc_hi':None,'brier_lo':None,'brier_hi':None,'delta_lo':None,'delta_hi':None}
    if not do:return fields
    tiles,j=np.unique(tile,return_inverse=True);m=len(tiles)
    if m<10:return fields
    W=weights(m)
    n=W@np.bincount(j)
    loss=(p-y)**2
    fields['brier_lo'],fields['brier_hi']=interval((W@np.bincount(j,weights=loss))/n)
    fields['delta_lo'],fields['delta_hi']=interval((W@np.bincount(j,weights=loss-(ref-y)**2))/n)
    if 0<y.sum()<len(y):
        plus=W@np.bincount(j,weights=y)
        den=plus*(n-plus)
        K=win_matrix(y,p,j,m)
        assert abs(K.sum()/y.sum()/(len(y)-y.sum())-auc(y,p))<1e-12
        draws=np.sum((W@K)*W,axis=1)
        fields['auc_lo'],fields['auc_hi']=interval(draws[den>0]/den[den>0])
    return fields
def summary(a,k,h,cohort,period,routed=False,boot=True,fixed_min=1095):
    eligible=a.route if routed else a.ok
    n=int(eligible.sum())
    one=int((eligible&(a.n==1)).sum())
    missing=int((eligible&(a.n==0)).sum())
    base=dict(panel=k,lead=h,cohort=cohort,period=period,expected=len(a),expected_ids=len(np.unique(a.id)),
              issue_dates=len(np.unique(a.issue)),no_ref=int((~a.ref).sum()),thin_season=int((a.ref&~a.ok).sum()),
              other_route=int((a.ok&~eligible).sum()),available=n,availability=div(n,len(a)),
              forecast_ids=len(np.unique(a.id[eligible])),no_target=missing,single_day=one)
    assert len(a)==base['no_ref']+base['thin_season']+base['other_route']+n
    output=[]
    for threshold in (2,1):
        b=a[eligible&(a.n>=threshold)]
        assert len(b)==n-missing-one*(threshold==2)
        y=b.event.astype(float)
        assert np.all((y==0)|(y==1))
        details=dict(min_days=threshold,verified=len(b),fraction_verified=div(len(b),n),
            verified_ids=len(np.unique(b.id)),verified_issues=len(np.unique(b.issue)),blocks=len(np.unique(b.tile)),
            positives=int(y.sum()),event_rate=div(y.sum(),len(b)),ref_brier=score(y,b.p_prior),constant20_brier=score(y,np.full(len(y),.20)))
        for c in ('fixed','d60','d1458'):
            p=b['p_'+c]
            assert np.all((p>=0)&(p<=1))
            ages=b['age_'+c]
            assert np.all(ages>=dict(fixed=fixed_min,d60=60,d1458=1458)[c])
            within_n,within_auc=within(b.id,y,p)
            error=score(y,p)
            delta=error-score(y,b.p_d60) if len(y) else None
            ci=bootstrap(y,p,b.p_d60,b.tile,boot)
            output.append(dict(**base,**details,history=c,mean_p=div(p.sum(),len(p)),auc=auc(y,p),brier=error,
                delta_brier_vs_d60=delta,**ci,within_ids=within_n,within_auc_macro=within_auc,
                age_median=float(np.median(ages)) if len(ages) else None,age_gt1461=int((ages>1461).sum()),
                no_recent_support=int((b['support_'+c]==0).sum())))
    return output
def cut_dates(t,h):
    f=lambda x:np.array([date(d).month in (12,1) for d in x])
    return {'all':np.ones(len(t),bool),'issue_decjan':f(t),'target_decjan':f(t+h+3)}
def groups(a,k,h):
    t=issues(k,h)
    assert np.array_equal(t,a[0,:-1].issue) and a[0,-1].issue==dec(k)
    labels=cut_dates(t,h)
    for yr in sorted(set(date(d).year for d in t)):
        labels[str(yr)]=np.array([date(d).year==yr for d in t])
    sub=a[:,0]
    panels={'all':np.ones(len(a),bool),'time':~sub.held,'geo':sub.held}
    if k!='NEW':panels['live_ids']=sub.current
    if k=='GLCD':
        panels['fallback']=panels['all']
        panels['fallback_geo']=sub.held
        panels['also_cci']=np.isin(sub.id,I['CCI'])
    if k=='NEW':
        assert not set(sub.tile)&set(geo(i)[0] for i in I['GLCD'])
    for cohort,mask in panels.items():
        rows=a[mask]
        use_route=cohort.startswith('fallback')
        for period,when in labels.items():
            if period.isdigit() and cohort not in ('all','geo','time'):continue
            yield from summary(rows[:,:-1][:,when].ravel().view(np.recarray),k,h,cohort,period,use_route,not period.isdigit())
        yield from summary(rows[:,-1],k,h,cohort,'dec28',use_route)
def controls(a,k,h):
    rows=[]
    if k=='NEW':return rows
    v=a[:,:-1].ravel().view(np.recarray)
    for group,hold,days in [('time',False,1),('geo',True,1),('geo_two',True,2)]:
        b=v[v.ok&(v.n>=days)&(v.held==hold)]
        if k=='CCI':
            if days==2:continue
            report=obj('benchmarks.json')[str(h)]['rolling_'+('geographic' if hold else 'temporal')]
        else:
            report=obj('GLCD-validation.json')['season'+str(h)]['stricter' if days==2 else 'space_time' if hold else 'time']
        y=b.event.astype('f4');p=b.p_raw.astype('f4')
        br=score(y,p);area=auc(y,p)
        assert len(y)==report['n'] and len(np.unique(b.id))==report['lakes'] and abs(br-report['season_brier'])<1e-6
        if k=='CCI':assert abs(area-report['auc'])<1e-10
        rows.append(dict(panel=k,lead=h,split=group,n=len(y),ids=len(np.unique(b.id)),reported_brier=report['season_brier'],
                         reconstructed_brier=br,reported_auc=report['auc'] if k=='CCI' else None,reconstructed_auc=area))
    return rows
def lake_table(a,k,h):
    out=[]
    for ix,i in enumerate(I[k]):
        v=a[ix,:-1]
        b=v[v.ok&(v.n>=2)]
        out.append(dict(panel=k,lead=h,hydrolakes=i,country=meta[i][2],latitude=meta[i][0],longitude=meta[i][1],
            tile=int(v.tile[0]),held=int(v.held[0]),live_cohort=int(v.current[0]) if k!='NEW' else None,
            expected=len(v),available=int(v.ok.sum()),same_product_primary=int(v.route.sum()) if k!='NEW' else None,
            unseen=int((v.ok&(v.n==0)).sum()),single_day=int((v.ok&(v.n==1)).sum()),verified_two=len(b),
            positives=int(b.event.sum()),brier_fixed=score(b.event,b.p_fixed),brier_d60=score(b.event,b.p_d60)))
    return out
def run():
    reports=[];cross=[];lakes=[]
    with np.load(here/'AlgaDoc-calendar.npz',allow_pickle=False) as f:
        for h in (14,30):
            for k in I:
                a=f[k+str(h)].view(np.recarray)
                cross+=controls(a,k,h)
                lakes+=lake_table(a,k,h)
                reports.extend(groups(a,k,h))
                print(k,h,len(reports),flush=True)
    writecsv('kpi',reports)
    writecsv('benchmark-parity',cross)
    writecsv('by-lake',lakes)
if __name__=='__main__':run()
