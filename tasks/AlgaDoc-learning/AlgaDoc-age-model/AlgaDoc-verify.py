"""Integrity, independent metrics and issue-date coverage. Never fit a calibrator on held observations."""
from pathlib import Path
import runpy
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-data.py'))).items() if not k.startswith('__')})
from sklearn.metrics import roc_auc_score,brier_score_loss
import sklearn,platform

def numeric(v):
    if v=='':return None
    try:return int(v)
    except ValueError:
        try:return float(v)
        except ValueError:return v
def load(name):return [{k:numeric(v) for k,v in r.items()}for r in csvrows(file(name+'.csv'))]
def almost(x,y):
    if x is None or y is None:assert x==y,(x,y)
    else:assert abs(x-y)<2e-11,(x,y)
def bounded(summary):
    key=lambda r:(r['history'],r['lead'],r['split'],r['period'],r['min_days'])
    result={key(r):r for r in summary}
    assert len(result)==len(summary)==240
    for r in summary:
        assert r['forecast']==r['target_absent']+r['insufficient_days']+r['verified']
        assert r['verified']<=r['forecast']<=r['expected']
        assert r['ids']<=r['forecast_ids'] and r['blocks']<=r['ids']
        if r['verified']:
            almost(r['gain_brier'],r['rolling_brier']-r['candidate_brier'])
            if 0<r['positives']<r['verified']:almost(r['gain_auc'],r['candidate_auc']-r['rolling_auc'])
        if r['period']!='all':continue
        if r['split']=='all':
            for label in ('forecast','verified','positives','ids','blocks'):
                n=sum(result[r['history'],r['lead'],s,'all',r['min_days']][label] for s in ('time','geo'))
                assert n==r[label]
    return result
def test_lead(h,maps,a,p,cal,sc):
    t=p.issue[0,:-1].astype(int)
    assert np.all(np.diff(t)==7) and t[0]==day('2021-01-03') and max(t+h+6)<=day('2022-12-31')
    direct=local=boot=0
    for group in ('all','time','geo'):
        idmask=(np.ones(len(p),bool) if group=='all' else p.held[:,0]==(group=='geo'))
        for period in ('all','issue_decjan','year2021','year2022','paired2021','paired2022','issue_phase28','target_decjan','dec28'):
            timeflag=np.ones(len(t),bool)
            if period=='issue_decjan':timeflag=np.array([iso(x)[5:7]in ('12','01')for x in t])
            if period=='target_decjan':timeflag=np.array([iso(x+h+3)[5:7] in ('12','01')for x in t])
            if period=='issue_phase28':
                d=np.abs((t+1)%365.2425-(today+1)%365.2425)
                timeflag=(d<=28)|(d>=365.2425-28)
            if period.startswith('year'):timeflag=np.array([iso(x)[:4]==period[-4:]for x in t])
            mask=(a.n[:,:-1]>=2)&p.ok[:,:-1]&idmask[:,None]&timeflag[None,:]
            if period.startswith('paired'):
                j=len(t)-52
                pair=mask[:,:j]&mask[:,52:]
                mask=np.zeros_like(mask)
                if period=='paired2021':mask[:,:j]=pair
                else:mask[:,52:]=pair
            mask=np.column_stack([mask,np.zeros(len(a),bool)])
            if period=='dec28':
                mask[:,:-1]=False
                mask[:,-1]=p.ok[:,-1]&idmask&(a.n[:,-1]>=2)
            r=maps['d1458',h,group,period,2]
            b=p[mask];y=a.event[mask].astype(float)
            assert len(y)==r['verified']and int(y.sum())==r['positives']
            assert len(set(b.id))==r['ids']and len(set(b.tile))==r['blocks']
            for method,v in [('rolling',b.rolling),('candidate',b.probability)]:
                almost(brier_score_loss(y,v),r[method+'_brier'])
                almost(roc_auc_score(y,v),r[method+'_auc'])
                direct+=1
                if period=='all' and group!='all':
                    bins=[row for row in cal if row['lead']==h and row['model']==method and row['split']==group]
                    assert len(bins)==10 and sum(row['n']for row in bins)==len(y)
                    for bin in bins:
                        m=(v>=bin['lower'])&((v<bin['upper'])|(bin['upper']==1))
                        assert int(m.sum())==bin['n']and int(y[m].sum())==bin['positives']
                        if m.any():
                            almost(y[m].mean(),bin['observed'])
                            almost(v[m].mean(),bin['probability'])
                    # Direct per-lake ranks. Identities are already sorted by lake.
                    split=np.flatnonzero(np.diff(b.id))+1
                    per=[roc_auc_score(yy,vv)for yy,vv in zip(np.split(y,split),np.split(v,split)) if np.ptp(yy)>0]
                    assert len(per)==r['both_class_ids']
                    almost(float(np.mean(per)),r['within_'+method+'_auc'])
                    local+=len(per)
                if period=='all'and group=='geo':
                    tiles,ix=np.unique(b.tile,return_inverse=True)
                    K=sc['pair_matrix'](y,v,ix,len(tiles))
                    for w in sc['draws'](len(tiles))[::200]:
                        expected=roc_auc_score(y,v,sample_weight=w[ix])
                        pos=w[ix].dot(y)
                        almost(expected,(w@K@w)/(pos*(w[ix].sum()-pos)))
                        boot+=1
            if period=='all':
                gain=(y-b.rolling)**2-(y-b.probability)**2
                tile={}
                for j in np.split(np.arange(len(b)),np.flatnonzero(np.diff(b.id))+1):
                    tile.setdefault(int(b.tile[j[0]]),[]).append(gain[j].mean())
                value=np.array([np.mean(tile[tile_id]) for tile_id in sorted(tile)])
                almost(value.mean(),r['equal_tile_gain'])
                weights=sc['draws'](len(value))
                low,high=np.quantile((weights@value)/len(value),[.025,.975])
                almost(low,r['equal_tile_gain_lo']);almost(high,r['equal_tile_gain_hi'])
    return dict(lead=h,metric_pairs=direct,within_lake_auc_checks=local,weighted_auc_checks=boot)
def guard():
    calc=source('candidate')['estimate']
    sample=read(5,refend)
    assert calc(sample,refend+GAP-1,14,product='Lakes_cci') is None
    assert calc(sample[:10],today,30,product='Lakes_cci')is None
    for product,lead in [('GLCD250-MOD',14),('OLCI',14),('Lakes_cci',7)]:
        try:calc(sample,today,lead,product=product)
        except ValueError:continue
        raise AssertionError('Product or horizon accepted incorrectly')
    for bad in [sample[::-1],np.vstack([sample,sample[-1]])]:
        try:calc(bad,today,14,product='Lakes_cci')
        except ValueError:continue
        raise AssertionError('Non-unique or unordered dates accepted')
def compare_archive(rows):
    old=csvrows(ev/'AlgaDoc-kpi.csv')
    n=0
    for r in old:
        period='year'+r['period']if r['period'].isdigit()else r['period']
        if r['panel']!='CCI' or r['history'] not in ('d1458','fixed'):continue
        k=(r['history'],int(r['lead']),r['cohort'],period,int(r['min_days']))
        if k not in rows:continue
        e=rows[k]
        for v,w in [('blocks','blocks'),('verified_ids','ids'),('verified','verified'),('available','forecast'),('expected','expected')]:
            assert int(r[v])==e[w],(k,v)
        almost(numeric(r['auc']),e['rolling_auc'])
        almost(numeric(r['brier']),e['rolling_brier'])
        n+=1
    assert n>=100
    return n
def run():
    locked();check_prior();guard()
    stamp=json.loads(file('prediction-manifest.json').read_text())
    audit=json.loads(file('independent.json').read_text())
    assert stamp['sha256']==sha(file('predictions.npz'))==audit['forecasts']
    assert audit['method']==sha(file('independent.py'))
    assert audit['seal']==stamp['seal']==sha(file('seal.json'))
    summary=load('metrics');maps=bounded(summary)
    cal=load('calibration')
    for r in audit['audit']:
        row=maps['d1458',r['lead'],'all','all',2]
        assert r['all_weekly']==row['forecast'] and r['weekly_strict']==row['verified']
    scorer=source('score')
    checked=[]
    with np.load(file('predictions.npz'),allow_pickle=False) as f,np.load(ev/'AlgaDoc-calendar.npz',allow_pickle=False) as obs:
        for h in (14,30):
            checked.append(test_lead(h,maps,obs['CCI'+str(h)].view(np.recarray),f['d1458_'+str(h)].view(np.recarray),cal,scorer))
    prior=compare_archive(maps)
    decision=json.loads(file('decision.json').read_text())
    for d in decision['outcome']:
        assert not d['enabled'] and d==scorer['gate'](summary,d['lead'])
    support=load('support')
    snapshot=[]
    for h in (14,30):
        section=[r for r in support if r['lead']==h]
        assert len(section)==maps['d1458',h,'live_ids','all',2]['forecast_ids']
        snapshot.append(dict(lead=h,live_ids=len(section),no_matched_test=sum(r['above_observed'] is None for r in section),
            above_max_historical_weight=sum(r['above_observed']==1 for r in section),
            median_live_weight=float(np.median([r['season_weight']for r in section])),
            median_per_id_max_test_weight=float(np.median([r['max_verified_weight']for r in section if r['max_verified_weight']is not None]))))
    main=[r for r in summary if r['history']=='d1458'and r['min_days']==2 and r['split'] in ('time','geo','all') and r['period']not in ('target_decjan','issue_phase28')]
    write('summary',dict(**decision,warning='Retrospective research. No live skill claim or automatic substitution.',
        input_utc=settings['captured_utc'],reviewed_test_aggregates=True,bootstrap_draws=2000,
        current_support=snapshot,metrics=main))
    paths=[p for p in here.glob('AlgaDoc-*') if p.name not in ('AlgaDoc-handoff.md','AlgaDoc-verification.json')]
    result=dict(checks=checked,prior_slices=prior,sha256={p.name:sha(p)for p in paths},
                python=platform.python_version(),numpy=np.__version__,sklearn=sklearn.__version__)
    write('verification',result)
    print('Verified',checked,'prior matches',prior,'files',len(paths))
if __name__=='__main__':run()
