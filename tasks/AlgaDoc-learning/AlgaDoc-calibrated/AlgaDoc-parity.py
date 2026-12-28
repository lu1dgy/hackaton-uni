"""Full single-date replay plus independently computed features for sampled actual lake dates."""
from pathlib import Path
import runpy
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-data.py'))).items()if not k.startswith('__')})
import types
def original():
    pkg='AlgaDoc_frozen_glcd'
    sys.modules[pkg]=types.ModuleType(pkg)
    sys.modules[pkg].__path__=[]
    mods={}
    for m in ('sources','archive','features','prepare','modelfeatures'):
        path='code/'+m+'.py'
        code=pinned(path)
        unit=types.ModuleType(pkg+'.'+m)
        unit.__file__=str(tmp/path)
        unit.__package__=pkg
        sys.modules[unit.__name__]=unit
        exec(compile(code,unit.__file__,'exec'),unit.__dict__)
        mods[m]=unit
    return mods
def check_vector(series,d,h,vector,model):
    # Direct chronological calculation using individual dates, no circular range indexing.
    z=series[(series[:,0]>=day('2002-01-01'))&(series[:,0]<=d-727)]
    old=z[:,0]<day('2017-01-01')
    x=z[:,1]
    cutoff=np.percentile(x[old],80)
    def near(when,width=28):
        diff=np.abs(((z[:,0]+1)%365.2425)-((int(when)+1)%365.2425))
        return np.minimum(diff,365.2425-diff)<=width
    m=near(d+h+3)
    v=x>cutoff
    log_ratio=np.array([max(-2,min(2,math.log(q/cutoff)))if q>0 else -2. for q in x])
    def level(y,width=28):
        sel=near(d+h+3,width)
        hist=sel&old
        prior=np.mean(y[hist]) if hist.any()else np.mean(y[m&old])
        current=sel&~old
        return (15*prior+y[current].sum())/(15+int(current.sum()))
    p=level(v)
    logit=math.log(max(.01,min(.99,p))/max(.01,min(.99,1-p)))
    centre=level(log_ratio)
    weeks={}
    for pos,val in zip(z[:,0].astype(int),x):
        start=pos-(pos-d-h)%7
        if start<day('2002-01-01') or start+6>d-727:continue
        diff=abs(((start+4)%365.2425)-((d+h+4)%365.2425))
        if min(diff,365.2425-diff)<=28:weeks.setdefault(start,[]).append(val)
    weekly=[np.median(vals)>cutoff for vals in weeks.values() if len(vals)>=2]
    recent=(~m)&(~old)
    change_h=change_x=0.
    for idx in np.flatnonzero(recent):
        sub=old&near(z[idx,0])
        change_h+=float(v[idx])-(v[sub].sum()+2)/(sub.sum()+10)
        change_x+=log_ratio[idx]-(log_ratio[sub].sum()+10*log_ratio[old].mean())/(sub.sum()+10)
    features=np.array([logit,level(v,14)-p,level(v,56)-p,centre,
        math.sqrt(max(level(log_ratio**2)-centre**2,0)),level(np.abs(log_ratio)<=.10),
        (sum(weekly)+15*p)/(len(weekly)+15)-p,math.log1p((m&old).sum()),
        p-v[m&old].mean(),centre-log_ratio[m&old].mean(),change_h/(recent.sum()+30),change_x/(recent.sum()+30)])
    assert np.allclose(features,vector,atol=3e-8,rtol=0),(features,vector)
    adjustment=model['intercept']+sum(coef*max(-4,min(4,(v-b)/s))for v,b,s,coef in zip(features,model['center'],model['scale'],model['weights']))
    return round(1/(1+math.exp(-logit-adjustment)),5)
def set_up():
    models=read_json('all-fits');last=read_json('weights')
    assert last['enabled'] is False
    artifacts={}
    for cut in [2019,2020,2021]:
        item={**last,'models':{str(h):models[str(cut)]['full'+str(h)]for h in (14,30)}}
        artifacts[cut]=item
    assert artifacts[2021]==last
    return models,artifacts
def audit(a,h,tag,mods,models,artifacts,examples):
    term=mods['modelfeatures']
    pos=term.NAMES.index('recent_season_p')
    t=a.issue[0].astype(int)
    nseries=manual=single=scalar=0
    rng=np.random.default_rng(8181+h)
    selected=set(map(int,rng.choice(a.id[:,0],min(32,len(a)),replace=False)))
    for j,key in enumerate(a.id[:,0]):
        i=int(key)
        meta_i=meta[str(i)]
        assert a.held[j,0]==mods['prepare'].held(*meta_i[:2])
        history=read(i,day('2024-12-31'))
        ref=term.build(history[history[:,0]<day('2017-01-01')],meta_i,t,h)
        if ref is None:
            assert not a.ok[j].any()
            continue
        assert np.array_equal(ref[1],a.ok[j])and np.array_equal(ref[3],a.nref[j])and np.all(a.p80[j]==ref[2])
        nseries+=1
        cols=np.flatnonzero(a.ok[j])
        if not len(cols):continue
        # A different model release is used for each year. Validate it on a physically truncated record.
        sampled_col=int(rng.choice(cols)) if i in selected else -1
        for col in cols:
            when=int(t[col])
            cut=when-727
            first_unavailable=history[:,0].searchsorted(cut,side='right')
            prefix=history[:first_unavailable]
            through=int(a.train_end[j,col])
            assert through==date(when).year-3 and day(str(through)+'-12-31')<=cut
            assert prefix[-1,0]==a.last[j,col]<=cut
            active=artifacts[through]
            result=apply['predict'](active,prefix,when,h,product=PRODUCT)
            assert result is not None and result['p80']==a.p80[j,col] and result['last_used']==int(prefix[-1,0])
            assert result['probability']==a.full[j,col] and result['rolling']==a.rolling[j,col],(i,h,when)
            incumbent=term.build(prefix,meta_i,[when],h)
            assert incumbent[1][0] and round(float(incumbent[0][0,pos]),5)==a.rolling[j,col],(i,h,when,'control')
            assert incumbent[2]==a.p80[j,col]
            single+=1
            if col==sampled_col:
                # Even if passed the complete series, the service must produce the same result.
                extra=apply['predict'](active,history,when,h,product=PRODUCT)
                assert extra==result
                v=apply['features'](history,[when],h,product=PRODUCT)['X'][0]
                independently=check_vector(history,when,h,v,active['models'][str(h)])
                assert independently==result['probability']
                manual+=1
                for arm in ('full','calibration','season'):
                    model=models[str(through)][arm+str(h)]
                    diff=(v[:len(model['weights'])]-model['center'])/model['scale']
                    score=v[0]+model['intercept']+sum(np.clip(diff,-4,4)*model['weights'])
                    assert round(1/(1+math.exp(-score)),5)==a[arm][j,col]
                    scalar+=1
                examples.append(dict(partition=tag,lead=h,hydrolakes=i,issue=iso(when),through=through,
                     cutoff=iso(cut),last_used=iso(prefix[-1,0]),rolling=result['rolling'],candidate=result['probability'],
                     scalar_reference=independently,experimental=1))
    assert single==int(a.ok.sum())
    return dict(lead=h,section=tag,single_issue=single,expected=a.size,series=nseries,independent_vectors=manual,scalar_weights=scalar)
def current(mods,artifact):
    result=[]
    roster={int(r['hydrolakes']):r for r in csv.DictReader(io.StringIO(pinned('outlook.csv').decode('utf-8-sig')))}
    assert today-GAP==day('2024-12-31')
    for h in (14,30):
        eligible=primary=0
        for i in ids:
            a=read(i,today-GAP)
            p=apply['predict'](artifact,a,today,h,product=PRODUCT)
            original=mods['modelfeatures']
            base=original.build(a,meta[str(i)],[today],h)
            if base is None or not base[1][0]:
                assert p is None
                continue
            assert p['rolling']==round(float(base[0][0,original.NAMES.index('recent_season_p')]),5)
            eligible+=1
            if roster[i]['product'+str(h)]==PRODUCT:
                assert p['rolling']==float(roster[i]['p'+str(h)])
                primary+=1
        result.append(dict(lead=h,all_product_ids=eligible,primary_ids=primary))
    return result
def run():
    frozen()
    models,artifacts=set_up()
    mods=original()
    output=[];cases=[]
    with np.load(file('forecasts.npz'),allow_pickle=False)as f:
        for h in (14,30):
            for tag in ('validation','test','external','dec28'):
                slot=audit(f[tag+str(h)].view(np.recarray),h,tag,mods,models,artifacts,cases)
                output.append(slot)
                print(slot,flush=True)
    now=current(mods,artifacts[2021])
    table('parity-cases',cases)
    write('parity',dict(replays=output,current=now,artifact_sha=sha(file('weights.json')),forecast_sha=sha(file('forecasts.npz')),
                       method_sha=sha(file('parity.py')),cases_sha=sha(file('parity-cases.csv'))))
if __name__=='__main__':run()
