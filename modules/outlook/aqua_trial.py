"""Prespecified 2023–26 MODIS Aqua trial. See AlgaDoc-Aqua.md for outcome and gates."""
import datetime as dt,io,zipfile,json,math
from collections import Counter,defaultdict
import numpy as np
from sklearn.linear_model import Ridge
from .power import station
from .forecast import DATA,read,utc
from .archive import day,iso
from .prepare import held
from .updated import eligibility
from .field import save

from .aqua_model import target,inputs

def build():
    rows={h:[] for h in (14,30)}
    live={h:{} for h in rows}
    now=day(str(utc()))
    with zipfile.ZipFile(DATA/'AlgaDoc-measurements.zip')as obs,zipfile.ZipFile(DATA/'AlgaDoc-POWER.zip')as weather:
        for p in obs.namelist():
            if not p.startswith('aqua/'):continue
            key=p.split('/')[1]
            meta=read('lakes').get(key) or read('more-lakes').get(key)
            if not meta or key+'.npz' not in weather.NameToInfo:continue
            y,x=meta[:2]
            test=int(held(y,x))
            block=int((y+90)//5)*100+int((x+180)//5)
            details,raw=station(io.BytesIO(weather.read(key+'.npz')))
            if max(abs(details['point'][0]-x),abs(details['point'][1]-y))>.002:continue
            start=day(details['start'])
            a=[r for r in json.loads(obs.read(p)) if eligibility('aqua',day(r[0])+9,r)=='ok' and day(r[0])<=now-9]
            if len(a)<2:continue
            dates=np.array([day(v[0]) for v in a])
            for h in rows:
                for j in range(1,len(a)+1):
                    current=j==len(a)
                    if current:
                        t=now;s=target(t,h)
                        if s is None:continue
                    else:
                        s=int(dates[j])-7
                        t=s-h
                        if target(t,h)!=s or iso(t)[:4]!=iso(s+7)[:4] or iso(t)<'2023-01-01':continue
                        if iso(t)>='2025-01-01' and iso(t-64)[:4]!=iso(t)[:4]:continue
                    k=int(np.searchsorted(dates,t-9,side='right'))-1
                    if k<0 or t-dates[k]>30:continue
                    prev=a[k]
                    features,clim=inputs(raw,start,t,s,prev,y)
                    if not features:continue
                    if current:
                        live[h][key]=(s,prev,features)
                        continue
                    rows[h].append([int(key),block,test,t,dates[k],dates[j],a[j][3],prev[3],clim,*features])
    return rows,live

def score(v,ctrl,old,clim,y,ids,blocks,q):
    def mae(x):return float(np.abs(x-y).mean())
    gain=np.abs(ctrl-y)-np.abs(v-y)
    lakes,idx=np.unique(ids,return_inverse=True)
    per_lake=np.bincount(idx,weights=gain)/np.bincount(idx)
    block_id=blocks[np.unique(ids,return_index=True)[1]]
    tiles,ti=np.unique(block_id,return_inverse=True)
    per_tile=np.bincount(ti,weights=per_lake)/np.bincount(ti)
    boot=np.random.default_rng(1487).choice(per_tile,(2000,len(tiles))).mean(axis=1)
    return dict(n=len(y),lakes=len(lakes),blocks=len(tiles),mae=mae(v),weather_mae=mae(ctrl),persistence_mae=mae(old),
            climate_mae=mae(clim),coverage80=float(np.mean(np.abs(v-y)<=q)),gain_ci95=np.percentile(boot,[2.5,97.5]).tolist())

def fit(rows,supply,h):
    out=dict(enabled=False,lead=h,eligible_now=len(supply))
    if not rows:return out,{}
    m=np.array(rows)
    i,b,g,t,x,d,y,prev,clim=m[:,:9].T
    assert np.all(x<=t-9) and np.all(x>=t-30) and np.all(d==t+h+7)
    assert len(np.unique(m[:,[0,3]],axis=0))==len(m)
    train=(g==0)&(d<day('2025-01-01'))
    dev=(g==0)&(t>=day('2025-01-01'))&(d<day('2026-01-01'))
    test=(g==0)&(t>=day('2026-01-01'))
    geo=(g==1)&(t>=day('2026-01-01'))
    out.update(train=int(train.sum()),train_lakes=len(set(i[train])),train_input_lake_days=len(set(zip(i[train],x[train]))),
               train_dates=len(set(x[train])),total=len(m))
    if train.any():
        import gzip
        from .timeline import BASE,pairs
        base=json.loads(gzip.decompress(BASE.read_bytes()))
        reference=set(base['ids'])
        previous=pairs(base['days'].get('aqua',{}),reference)
        used={(str(int(k)),iso(date))for k,date in zip(i[train],x[train])}
        out.update(train_first=min(d for k,d in used),train_last=max(d for k,d in used),
                   new_input_lake_days=len(used-previous),
                   new_input_lakes=len({k for k,d in used}-{k for k,d in previous}),
                   new_catalogue_ids=len({k for k,d in used}-reference))
    if train.sum()<200 or not all(q.any()for q in (dev,test,geo)):return out,{}
    assert d[train].max()<t[dev].min()-64 and d[dev].max()<min(t[test].min(),t[geo].min())-64
    assert not set(b[train])&set(b[geo]) and not set(i[train])&set(i[geo])
    X=m[:,9:]
    model=Ridge(alpha=10).fit(X[train],y[train])
    baseline=Ridge(alpha=10).fit(X[train,:-3],y[train])
    pred=np.clip(model.predict(X),-2,45)
    ref=np.clip(baseline.predict(X[:,:-3]),-2,45)
    old=json.loads((DATA.parent/'reference/AlgaDoc-Aqua-f43cb80.json').read_bytes())[str(h)]
    prior_pred=np.clip(X@np.array(old['weights'])+old['intercept'],-2,45)
    subsets=[('development',dev),('test',test),('geographic',geo)]
    def audit(p):
        q=float(np.quantile(np.abs(p[dev]-y[dev]),.8,method='higher'))
        data={'q80':q}
        ok=True
        for key,mask in subsets:
            r=score(p[mask],ref[mask],prev[mask],clim[mask],y[mask],i[mask],b[mask],q)
            r.update(first=iso(d[mask].min()),last=iso(d[mask].max()))
            data[key]=r
            if r['lakes']<15 or r['blocks']<8 or r['mae']>=min(r[k]for k in ['persistence_mae','climate_mae','weather_mae']):ok=False
        data['enabled']=bool(ok and data['geographic']['gain_ci95'][0]>0)
        return data
    trial=audit(pred)
    reference=audit(prior_pred)
    paired=score(pred[geo],prior_pred[geo],prev[geo],clim[geo],y[geo],i[geo],b[geo],trial['q80'])
    better=all(trial[key]['mae']<reference[key]['mae'] for key,_ in subsets) and paired['gain_ci95'][0]>0
    renew=bool(trial['enabled'] and (not reference['enabled'] or better))
    out['refit']=dict(**trial,**{k:v for k,v in out.items() if k.startswith(('train','new_'))},
                    weights=model.coef_.tolist(),intercept=model.intercept_)
    out['reference_scores']=reference
    out['comparison']=dict(reference='f43cb80',geographic_gain_ci95=paired['gain_ci95'],replaced=renew,
                           reason='better_on_paired_data' if renew and better else 'only_refit_passed_controls' if renew
                           else 'retained_reference' if reference['enabled'] else 'both_unavailable')
    if renew:
        out.update(intercept=model.intercept_,weights=model.coef_.tolist(),**trial)
    else:
        out.update(old)
        out.update(reference)
    q=out['q80']
    out['checked_months']=sorted({iso(v-4)[5:7]for v in d[geo]} & {iso(v-4)[5:7]for v in d[test]})
    out['eligible_history']={str(k):n for k,n in Counter(map(int,i)).items()if n>=3}
    supported=Counter(map(int,i))
    issued={}
    if out['enabled']:
        for k,(s,prior,x) in supply.items():
            if supported[int(k)]<3:continue
            p=float(np.clip(np.dot(out['weights'],x)+out['intercept'],-2,45))
            issued[k]=dict(start=iso(s),end=iso(s+7),issued=str(utc()),input_date=prior[0],input_mean=prior[3],
                        value=round(p,2),interval80=[round(max(-2,p-q),2),round(min(45,p+q),2)],
                        source='MYD11A2 + NASA POWER',unit='°C',lead=h,history=supported[int(k)],season_checked=iso(s+3)[5:7] in out['checked_months'])
    out['published']=len(issued)
    return out,issued

def run():
    rows,live=build()
    report={};publish=defaultdict(list)
    for h in rows:
        report[h],forecasts=fit(rows[h],live[h],h)
        for k,r in forecasts.items():publish[k].append(r)
        print(h,{k:v for k,v in report[h].items() if k not in ('weights','eligible_history')})
    save('aqua-next',publish)
    (DATA/'AlgaDoc-aqua-trial.json').write_text(json.dumps(report,indent=1,allow_nan=False))
if __name__=='__main__':run()
