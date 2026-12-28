"""No fitting. Independent checks against the pinned implementation and weekly observations."""
import runpy,platform
from pathlib import Path
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-score.py'))).items() if not k.startswith('__')})
import sklearn
import importlib.util
def modules():
    package='AlgaDoc_pinned'
    sys.modules[package]=types.ModuleType(package)
    sys.modules[package].__path__=[]
    m={}
    for name in ('sources','archive','features','prepare','modelfeatures'):
        path='code/'+name+'.py'
        mod=types.ModuleType(package+'.'+name)
        mod.__file__=str(tmp/path);mod.__package__=package
        sys.modules[mod.__name__]=mod
        code=z.read(path)
        assert F['sha'](code)==src['sha256'][path]
        exec(compile(code,mod.__file__,'exec'),mod.__dict__)
        m[name]=mod
    return m
def audit(k,h,a,m):
    rng=np.random.default_rng(2891+h)
    assert list(a[:,0].id)==I[k]
    cols=np.r_[issues(k,h),dec(k)]
    assert np.all(a.issue==cols[None,:]) and np.all(a.lead==h)
    assert np.all(a.n<=7) and np.all(a.n>=0)
    assert np.array_equal(a.event>=0,(a.n>0)&a.ok)
    assert np.all(np.isnan(a.p_d60)==~a.ok)
    assert np.all(np.isnan(a.median)==(a.n==0))
    assert np.all(a.age_d1458[a.ok]>=1458) and np.all(a.age_d60[a.ok]>=60)
    assert np.all(a.age_fixed[a.ok]>=1095)
    assert np.all(a.ok==(a.ref&(a.support>=12)))
    assert not set(a.tile[a.held])&set(a.tile[~a.held])
    for i,flag in zip(a[:,0].id,a[:,0].held):
        assert m['prepare'].held(*meta[i][:2])==flag
    impl=m['features' if k=='CCI' else 'modelfeatures']
    idx=impl.NAMES.index('recent_season_rate' if k=='CCI' else 'recent_season_p')
    u=np.flatnonzero(a.ok.any(axis=1))
    select=np.sort(rng.choice(u,min(len(u),24),replace=False))
    truncated=checked=days=0
    for j in select:
        i=I[k][j];s=read(k,i)
        r=impl.build(s,meta[i],cols,h)
        assert r is not None
        X,ok,p80,n=r
        assert np.array_equal(ok,a[j].ok) and np.array_equal(n,a[j].support)
        assert p80==a[j,0].p80
        assert np.allclose(X[ok,idx],a[j].p_raw[ok],atol=1e-13,rtol=0)
        measured,count=m['features'].bounds(s,cols,h)
        assert np.array_equal(count,a[j].n) and np.array_equal(measured[count>0],a[j].median[count>0])
        checked+=len(cols)
        for l in np.unique(np.r_[np.flatnonzero(ok)[[0,-1]],rng.choice(np.flatnonzero(ok),2),len(cols)-1]):
            d=int(cols[l])
            obs=s[(s[:,0]>=d+h)&(s[:,0]<=d+h+6),1]
            days+=len(obs)
            if len(obs):assert np.median(obs)==a[j,l].median
            for label,limit in [('d60',d-60),('d1458',d-1458),('fixed',freeze(d))]:
                history=s[s[:,0]<=limit]
                assert history[-1,0]<=limit<d<d+h
                w,eligible,threshold,support=impl.build(history,meta[i],[d],h)
                assert threshold==p80 and eligible[0]==ok[l] and support[0]==n[l]
                if ok[l]:
                    assert round(float(w[0,idx]),5)==a[j,l]['p_'+label]
                    assert a[j,l]['age_'+label]==d-history[-1,0]
                truncated+=1
    return dict(panel=k,lead=h,selected_ids=len(select),reference_and_windows=checked,truncated=truncated,individual_days=days)
def intervals_check(b):
    y=b.event;p=b.p_fixed
    tiles,j=np.unique(b.tile,return_inverse=True)
    K=win_matrix(y,p,j,len(tiles))
    for w in weights(len(tiles))[:5]:
        observed=roc_auc_score(y,p,sample_weight=w[j])
        calc=w@K@w/np.sum(w[j]*y)/np.sum(w[j]*(1-y))
        assert abs(calc-observed)<1e-12
    n,u=within(b.id,y,p)
    local=[]
    for i in np.unique(b.id):
        r=b[b.id==i]
        if len(np.unique(r.event))==2:local.append(roc_auc_score(r.event,r.p_fixed))
    assert len(local)==n and abs(np.mean(local)-u)<1e-12
    return n
def loadcsv(name):return list(csv.DictReader((here/('AlgaDoc-'+name+'.csv')).open()))
def check():
    m=modules()
    result=[]
    kpi=loadcsv('kpi')
    cross=loadcsv('benchmark-parity')
    assert len(cross)==10
    assert all(abs(float(r['reported_brier'])-float(r['reconstructed_brier']))<1e-6 for r in cross)
    current=loadcsv('current')
    uniq={(r['hydrolakes'],r['lead']) for r in current}
    assert len(uniq)==len(current)==sum(r['status'+h]=='ok' for r in catalog.values() for h in ('14','30'))
    for r in current:
        orig=catalog[int(r['hydrolakes'])]
        assert orig['product'+r['lead']]==r['product'] and orig['mode'+r['lead']]=='season'
        assert float(orig['p'+r['lead']])==float(r['probability'])
    total=0
    recent=loadcsv('post-2022')
    assert not set(I['NEW'])&set(I['GLCD']) and not set(geo(i)[0]for i in I['NEW'])&set(geo(i)[0]for i in I['GLCD'])
    with np.load(here/'AlgaDoc-calendar.npz',allow_pickle=False) as f:
        for h in (14,30):
            t=post(h)
            mc=f['postCCI'+str(h)]
            mg=f['postGLCD'+str(h)]
            assert not mc[:,:,2].any() and not mg[:,t+h>day('2024-12-31'),2].any()
            assert np.all(mc[:,:,0]==mc[:,:,1])
            for j,i in enumerate(I['GLCD']):
                permitted=mg[j,:,0].astype(bool)
                if i in I['CCI']:permitted &= ~mc[I['CCI'].index(i),:,1].astype(bool)
                assert np.array_equal(permitted,mg[j,:,1])
            for k in I:
                a=f[k+str(h)].view(np.recarray)
                result.append(audit(k,h,a,m))
                if k=='NEW':
                    q=a[:,:-1].ravel().view(np.recarray)
                    total+=intervals_check(q[q.ok&(q.n>=2)])
                if k=='GLCD':
                    rows=np.flatnonzero(t+h+6<=day('2024-12-31'))
                    assert np.array_equal(t[rows],a[0,:-1].issue)
                    assert np.array_equal(mg[:,rows,0],a[:,:-1].ok) and np.array_equal(mg[:,rows,1],a[:,:-1].route)
                    assert np.array_equal(mg[:,rows,2],a[:,:-1].n)
                    cov=next(r for r in recent if r['panel']==k and r['lead']==str(h) and r['cohort']=='primary' and r['issue_year']=='2023-26' and r['season']=='all')
                    test=next(r for r in kpi if r['panel']==k and r['lead']==str(h) and r['cohort']=='fallback' and r['period']=='all' and r['min_days']=='2' and r['history']=='fixed')
                    assert cov['two_plus']==test['verified'] and cov['complete_archive']==test['available']
    assert all(int(r['post_pub_verified'])==0 for r in recent)
    assert len(kpi)==len({tuple(r[k] for k in ('panel','lead','history','cohort','period','min_days'))for r in kpi})
    for r in kpi+loadcsv('GLCD-age727'):
        assert int(r['available'])+int(r['other_route'])+int(r['no_ref'])+int(r['thin_season'])==int(r['expected'])
        assert int(r['verified'])==int(r['available'])-int(r['no_target'])-int(r['single_day'])*(r['min_days']=='2')
        if r['auc']:assert 0<float(r['positives'])<int(r['verified'])
        if int(r['blocks'])<10:assert not any(r[v]for v in ('auc_lo','brier_lo','delta_hi'))
    files=[p for p in here.glob('AlgaDoc-*') if p.name not in ('AlgaDoc-verification.json','AlgaDoc-handoff.md')]
    out=dict(python=platform.python_version(),numpy=np.__version__,sklearn=sklearn.__version__,crosscheck=result,
        published_probabilities=len(current),published_brier=len(cross),direct_weighted_bootstraps=10,
        checked_per_lake_aucs=total,kpi_rows=len(kpi),coverage_rows=len(recent),captured_utc=src['captured_utc'],
        sha256={p.name:F['sha'](p.read_bytes())for p in files})
    write('verification.json',text(out))
    print('verified',len(current),'live probabilities,',len(cross),'benchmarks,',sum(r['truncated'] for r in result),'truncated replays,',total,'within-lake AUCs,',len(files),'signed files')
if __name__=='__main__':check()
