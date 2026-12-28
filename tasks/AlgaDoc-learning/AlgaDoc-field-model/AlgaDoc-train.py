"""AlgaDoc Finnish laboratory models. Selection is limited to 2025 southern stations."""
from pathlib import Path
import runpy
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-core.py'))).items()if not k.startswith('__')})
model=source('model')
LAMBDA=(.03,.3,3.)
def example(s,part,h):
    t=grid(part,h)
    a=s['water'];b=s['disk']
    f=model['features'](a[:,:2],b[:,:2],t,h)
    if not f:return None
    when=f['issue']
    matched=np.isin(when+h,a[:,0])
    if not matched.any():return None
    labels=a[:,0].searchsorted(when[matched]+h)
    assert np.all(a[labels,0]==when[matched]+h)
    block={k:v[matched]for k,v in f.items()}
    count=len(labels)
    block.update(y=a[labels,1],station=np.full(count,s['station']),lake=np.full(count,s['lake']))
    return block
def dataset(data,part,h,code):
    blocks=[]
    for s in data.values():
        if s['method']!=code:continue
        assert s['lat']<62 and s['split']=='time'
        v=example(s,part,h)
        if v:blocks.append(v)
    a={k:np.concatenate([b[k]for b in blocks])for k in blocks[0]}
    ids,j,n=np.unique(a['station'],return_inverse=True,return_counts=True)
    a['w']=1/n[j]/len(ids)
    assert len(a['y'])>=30 and len(ids)>=10
    assert np.all(a['issue']-14>=a['latest']) and np.all(a['issue']-14>=a['diskday'])
    assert np.all(a['issue']+h<=bounds(part)[1]) and min(a['issue'])>=bounds(part)[0]
    return a
def fit(a,arm,penalty,h,code):
    k=model['ARMS'][arm]
    x=a['X'][:,:k]
    w=a['w']
    if arm=='secchi':
        usable=np.isfinite(x[:,9])
        if usable.sum()<30 or len(np.unique(a['station'][usable]))<10:return None
    mu=[];sd=[]
    for v in x.T:
        ok=np.isfinite(v)
        m=float(np.average(v[ok],weights=w[ok])) if ok.any() else 0.
        s=math.sqrt(np.average((v[ok]-m)**2,weights=w[ok])) if ok.any()else 0.
        mu.append(m);sd.append(max(.05,s))
    design=np.column_stack([np.ones(len(x)),model['transform'](x,mu,sd)])
    y=np.log(a['y']/a['median'])
    ridge=np.diag([0]+[penalty]*k)
    beta=np.linalg.solve(design.T@(w[:,None]*design)+ridge,design.T@(w*y))
    grad=design.T@(w*(design@beta-y))+ridge@beta
    assert abs(grad).max()<1e-10
    return dict(arm=arm,lead=h,method=code,lab_code=METHODS[code],sample='VESLA station, depth interval 0–2 m',unit='µg/L',
                train_through=iso(bounds('train')[1]),selected_through=iso(bounds('dev')[1]),input_lag=14,
                features=model['FEATURES'][:k],center=mu,scale=sd,penalty=penalty,weights=beta[1:].tolist(),intercept=float(beta[0]))
def quality(a,p):
    err=np.abs(np.log(p/a['y']))
    return float(a['w']@err),float(err.mean()),float(np.mean(np.abs(p-a['y'])))
def evaluate(a,p,part,arm,penalty,code,h):
    macro,mae,raw=quality(a,p)
    return dict(method=code,lead=h,part=part,arm=arm,penalty=penalty,n=len(p),stations=len(set(a['station'])),lakes=len(set(a['lake'])),
                first_issue=iso(a['issue'].min()),last_issue=iso(a['issue'].max()),first_sample=iso(a['issue'].min()+h),
                last_sample=iso(a['issue'].max()+h),latest_input=iso(a['latest'].max()),secchi=int((a['diskday']>=0).sum()),
                station_mae_log=macro,mae_log=mae,mae_ug_l=raw)
def run():
    locked()
    data={part:load(bounds(part)[1],training=True)for part in ('train','dev')}
    records=[];versions={};chosen={};predictions={}
    for code in METHODS:
        for h in (14,30):
            name=f'{code}_{h}'
            fitdata=dataset(data['train'],'train',h,code)
            dev=dataset(data['dev'],'dev',h,code)
            assert max(fitdata['issue'])+h<=min(dev['issue'])-30 and max(dev['issue'])+h<=bounds('test')[0]-30
            for part,a in [('train',fitdata),('dev',dev)]:
                for arm in ('median','seasonal','last'):
                    records.append(evaluate(a,a[arm],part,arm,None,code,h))
            lineup=[];versions[name]={};selected={}
            for arm,k in model['ARMS'].items():
                trials=[]
                for penalty in LAMBDA:
                    weights=fit(fitdata,arm,penalty,h,code)
                    if weights is None:continue
                    label=arm+'_'+str(penalty)
                    versions[name][label]=weights
                    for part,a in [('train',fitdata),('dev',dev)]:
                        prediction=model['estimate'](weights,a)
                        record=evaluate(a,prediction,part,arm,penalty,code,h)
                        records.append(record)
                    trials.append((record['station_mae_log'],k,-penalty,label))
                if trials:
                    best=min(trials)
                    selected[arm]=versions[name][best[3]]
                    lineup.append(best)
            winner=min(lineup)
            selected['winner']=versions[name][winner[3]]['arm']
            chosen[name]=selected
            print(name,'training',len(fitdata['y']),len(set(fitdata['station'])),'dev',len(dev['y']),len(set(dev['station'])),'choice',winner[3],flush=True)
            for part,a in [('train',fitdata),('dev',dev)]:
                p=model['estimate'](selected[selected['winner']],a)
                predictions[name+'_'+part]=np.column_stack([a[k]for k in ('lake','station','issue','latest','diskday','n','n_season','median','seasonal','last','y')]+[p])
    table('development',records)
    write('weights',dict(schema='AlgaDoc-VESLA-2026-v1',enabled=False,models=chosen))
    write('trials',versions)
    npz('development',**predictions)
    write('fit',dict(seal=sha(file('seal.json')),files={k:sha(file(k))for k in ('development.csv','weights.json','trials.json','development.npz')}))
if __name__=='__main__':run()
