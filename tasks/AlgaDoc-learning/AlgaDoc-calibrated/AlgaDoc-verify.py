"""AlgaDoc independent training, source, metric and export checks."""
from pathlib import Path
import runpy
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-data.py'))).items()if not k.startswith('__')})
from sklearn.metrics import roc_auc_score,brier_score_loss
import sklearn,scipy,platform
def typed(v):
    if not v:return None
    try:return int(v)
    except ValueError:
        try:return float(v)
        except ValueError:return v
def load(name):return [{k:typed(v) for k,v in row.items()}for row in csvrows(file(name+'.csv'))]
def close(a,b):assert abs(a-b)<1e-10,(a,b)
def training():
    code=source('train')
    models=read_json('all-fits')
    full=read_json('weights')
    logs={(r['lead'],r['through'],r['arm']):r for r in load('training')}
    checks=[];known={}
    for h in (14,30):
        for end in (2019,2020,2021):
            a=code['examples'](h,end)
            u,ix,n=np.unique(a[:,0],return_inverse=True,return_counts=True)
            known[h,end]=set(map(int,u))
            assert not set(u)&set(geo+external)
            assert not set(a[:,1])&tiles(geo+external)
            earliest=annual(end+3,end+3,h)[0]
            assert max(a[:,2])+h+6<=day(str(end)+'-12-31')<=earliest-GAP
            assert np.all(a[:,3]<=a[:,2]-GAP)
            assert a[:,2].min()>=day('2019-01-01') and a[:,2].max()<day('2022-01-01')
            for arm,k in code['ARMS'].items():
                item=models[str(end)][arm+str(h)]
                log=logs[h,end,arm]
                assert len(u)==log['lakes'] and len(a)==log['n'] and log['positives']==int(a[:,4].sum())
                if end==2021 and arm=='full':assert full['models'][str(h)]==item
                x=a[:,6:6+k]
                w=1/n[ix]
                center=np.average(x,axis=0,weights=w)
                scale=np.maximum(.05,np.sqrt(np.average((x-center)**2,axis=0,weights=w)))
                assert np.allclose(center,item['center'],atol=1e-12,rtol=0)
                assert np.allclose(scale,item['scale'],atol=1e-12,rtol=0)
                z=np.clip((x-center)/scale,-4,4)
                p=1/(1+np.exp(-x[:,0]-item['intercept']-z@item['weights']))
                diff=p-a[:,4]
                slope=np.average(diff[:,None]*z,axis=0,weights=w)+item['penalty']*np.asarray(item['weights'])
                gradient=max(abs(np.average(diff,weights=w)),max(abs(slope)))
                assert gradient<1e-5
                close(brier_score_loss(a[:,4],apply['rounded'](p)),log['fitted_brier'])
                checks.append(float(gradient))
    return dict(model_fits=len(checks),largest_gradient=max(checks)),known
def verify_rows(rows,calibration):
    idx={(r['lead'],r['split'],r['period'],r['min_days'],r['arm']):r for r in rows}
    assert len(idx)==len(rows)==248
    for r in rows:
        assert r['verified']+r['unobserved']+r['too_few_days']==r['available']<=r['expected']
        full=idx[r['lead'],r['split'],r['period'],r['min_days'],'full']
        assert all(r[k]==full[k] for k in ('expected','available','verified','ids','blocks','positives','dates','rolling_brier','rolling_auc','rolling_ece'))
        if r['verified']:
            close(r['gain_brier'],r['rolling_brier']-r['candidate_brier'])
            close(r['equal_lake_gain'],r['rolling_equal_lake_brier']-r['candidate_equal_lake_brier'])
        if r['blocks']<10:assert r['gain_brier_lo'] is None and r['gain_auc_hi']is None
        if r['min_days']==2 and r['period'] in ('all','issue_phase28','year2023','year2024'):
            bins=[b for b in calibration if b['lead']==r['lead']and b['split']==r['split']and b['period']==r['period']and b['arm']==r['arm']]
            assert len(bins)==10 and sum(b['n']for b in bins)==r['verified'] and sum(b['positives']for b in bins)==r['positives']
            if r['verified']:
                close(sum(b['n']*abs(b['mean_p']-b['rate'])for b in bins if b['n'])/r['verified'],r['candidate_ece'])
    prior=csvrows(ev/'AlgaDoc-GLCD-age727.csv')
    count=0
    for row in prior:
        if row['panel']=='GLCD':
            group={'all':'all','geo':'geo','fallback':'primary'}.get(row['cohort'])
        elif row['panel']=='NEW'and row['cohort']=='all':group='external'
        else:group=None
        key=(int(row['lead']),group,row['period'],int(row['min_days']),'full')
        if key not in idx:continue
        r=idx[key]
        assert int(row['verified'])==r['verified'] and int(row['verified_ids'])==r['ids']
        if row['auc']:close(float(row['auc']),r['rolling_auc'])
        if row['brier']:close(float(row['brier']),r['rolling_brier'])
        count+=1
    return idx,count
def independent_scores(idx,known):
    m=source('metrics')
    weighted=direct=0
    seen=[]
    with np.load(file('forecasts.npz'),allow_pickle=False) as f:
        for h in (14,30):
            for tag in ('validation','test','external','dec28'):
                a=f[tag+str(h)].view(np.recarray)
                labels=np.full(a.shape,-1)
                for j,key in enumerate(a.id[:,0]):
                    history=read(int(key),day('2024-12-31'))
                    t=a.issue[j].astype(int)
                    starts=history[:,0].searchsorted(t+h)
                    ends=history[:,0].searchsorted(t+h+7)
                    for col in np.flatnonzero(a.ok[j]&((ends-starts)>=2)):
                        median=np.median(history[starts[col]:ends[col],1])
                        labels[j,col]=int(median>a.p80[j,col])
                if tag=='test':
                    panels={'time':~a.held,'geo':a.held,'all':np.ones(a.shape,bool)}
                else:panels={('all' if tag=='dec28'else tag):np.ones(a.shape,bool)}
                for name,mask in panels.items():
                    ok=mask&(labels>=0)
                    b=a[ok];y=labels[ok]
                    period='dec28' if tag=='dec28'else 'all'
                    r=idx[h,name,period,2,'full']
                    assert len(y)==r['verified'] and int(y.sum())==r['positives'] and len(set(b.id))==r['ids']
                    for method,values in [('rolling',b.rolling),('candidate',b.full)]:
                        close(roc_auc_score(y,values),r[method+'_auc'])
                        close(brier_score_loss(y,values),r[method+'_brier'])
                        close(float(np.mean([np.mean((y[b.id==i]-values[b.id==i])**2) for i in np.unique(b.id)])),r[method+'_equal_lake_brier'])
                        bins=np.minimum(9,(values*10).astype(int))
                        calibration=sum(abs(np.sum(y[bins==k]-values[bins==k]))for k in range(10))/len(y)
                        close(calibration,r[method+'_ece'])
                        direct+=1
                        if name in ('geo','external'):
                            tiles_seen,j=np.unique(b.tile,return_inverse=True)
                            mat=m['pair_matrix'](y,values,j,len(tiles_seen))
                            for w in m['draws'](len(tiles_seen))[::250]:
                                pos=w[j]@y
                                close(w@mat@w/(pos*(w[j].sum()-pos)),roc_auc_score(y,values,sample_weight=w[j]))
                                weighted+=1
                    for year in np.unique(b.train_end):
                        part=b[b.train_end==year]
                        known_ids=known[h,int(year)]
                        appeared=set(part.id)&known_ids
                        if name in ('geo','external'):assert not appeared
                        seen.append(dict(lead=h,split=name,period=period,trained_through=int(year),verified_ids=len(set(part.id)),
                                  also_in_training=len(appeared),shared_tiles=len(set(part.tile)&tiles(known_ids))))
    table('overlap',seen)
    return dict(direct_scores=direct,weighted_auc_checks=weighted)
def guards():
    weights=read_json('weights')
    data=read(ids[0],today)
    predict=apply['predict']
    assert not weights['enabled']
    for prod,t,h in [('Lakes_cci',today,14),('OLCI',today,30),(PRODUCT,today,7),(PRODUCT,day('2023-01-01'),14)]:
        try:predict(weights,data,t,h,product=prod)
        except ValueError:continue
        raise AssertionError('Product, date or horizon was accepted in error')
    assert predict(weights,data[:1],today,14,product=PRODUCT)is None
def run():
    frozen()
    parity=read_json('parity')
    assert parity['forecast_sha']==sha(file('forecasts.npz')) and parity['artifact_sha']==sha(file('weights.json'))
    assert parity['method_sha']==sha(file('parity.py')) and parity['cases_sha']==sha(file('parity-cases.csv'))
    total=sum(r['single_issue']for r in parity['replays'])
    assert total==sum(r['issued'] for r in read_json('predicted')['calendar'].values())
    guards()
    fits,known=training()
    rows=load('metrics')
    idx,nprior=verify_rows(rows,load('calibration'))
    metrics=independent_scores(idx,known)
    decision=read_json('decision')
    assert decision['gates']==[source('evaluate')['gate'](rows,h)for h in (14,30)]
    selected=[r for r in rows if r['arm']=='full' and r['min_days']==2 and r['split'] in ('all','time','geo','primary','external','validation')and r['period']in ('all','issue_phase28')]
    write('summary',dict(**decision,training=[r for r in load('training') if r['arm']=='full'],checks=metrics,metrics=selected,
            weights_for_2024_and_later='AlgaDoc-weights.json',current_control_replay=parity['current'],
            warning='Retrospective only. Model is disabled. No live-outcome verification.'))
    files=[p for p in here.glob('AlgaDoc-*')if p.name not in ('AlgaDoc-verification.json','AlgaDoc-handoff.md')]
    result=dict(sha256={p.name:sha(p)for p in files},**fits,**metrics,independent_source_comparisons=nprior,
                predicted_rows=total,exact_application_checks=sum(r['independent_vectors']for r in parity['replays']),
                numpy=np.__version__,sklearn=sklearn.__version__,scipy=scipy.__version__,python=platform.python_version())
    write('verification',result)
    print('Verified',total,'predictions,',nprior,'prior slices,',fits,'and',metrics)
if __name__=='__main__':run()
