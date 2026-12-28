"""AlgaDoc. Four-year input delay on the Lakes_cci scale, train once in 2021."""
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import zipfile

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit,logit
from sklearn.metrics import roc_auc_score

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from modules.outlook.archive import DATA,CACHE,day,iso,load
from modules.outlook.anomalies import contrasts,TERMS
from modules.outlook.features import phase,bounds
from modules.outlook.prepare import held
from modules.outlook.power import station

WORK=Path(os.environ.get('MLDIR',CACHE.parent/'parallel/AlgaDoc-seasonal'))
POWER_SHA='65f6fecfc478867cff920103f3541a3342aac4f8eebd0a0448ee97346286445e'
def pinned_power():
    name='AlgaDoc-POWER.zip'
    source=DATA/name
    obj=HERE.parents[1]/'.git/lfs/objects'/POWER_SHA[:2]/POWER_SHA[2:4]/POWER_SHA
    for p in (WORK/name,obj,source):
        if p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==POWER_SHA:return p
    raise ValueError('Provide the POWER archive from revision fe7823b in '+str(WORK/name))
GAP=1458
B=day('2017-01-01')
E=day('2016-01-01')
TEST=day('2022-01-01')
END=day('2023-01-01')
PENALTY=100
CENTER=day('2026-12-28')
COLUMNS=['intercept','rolling_logit','legacy_season_logit_diff','post2016_logit_diff',
         'nonseason_shift','local_ratio','median_ratio','support','recent_support',
         'old_global_rate','seasonal_spread','newer_global_rate']
HEADER=['id','block','split','issue','n','y','rolling','last_water_day']
WIDTH=len(HEADER)
REGIMES=('fit','development','time','geography')


def tile(coords):
    lat,lon=coords[:2]
    b=int((lat+90)//5)*100+int((lon+180)//5)
    v=int(hashlib.sha256(f'AlgaDoc/2021/{b}'.encode()).hexdigest()[:8],16)%4
    return b,2 if held(lat,lon) else int(v==0)


def circular(x,y):
    return np.abs((x-y+182.62125)%365.2425-182.62125)<=28


def features(a,issues,h):
    """Return one fixed set of features per lake. All water at or before D−1458."""
    t=np.atleast_1d(issues).astype(int)
    if h not in (14,30) or np.any(t-GAP<B-1):raise ValueError('incomplete base')
    x=a[(a[:,0]>=day('2002-01-01'))&(a[:,0]<=t.max()-GAP),:2]
    date=x[:,0].astype(int)
    if not np.isfinite(x).all() or np.any(np.diff(date)<=0) or np.any(x[:,0]!=date):raise ValueError('history')
    ref=date<B
    if ref.sum()<60 or np.ptp(date[ref])<730:return
    p50,p80=np.percentile(x[ref,1],[50,80])
    if not p80>p50>=0:return
    z=(x[:,1]>p80).astype(float)
    ratio=np.minimum(4,x[:,1]/p80)
    season=circular(phase(t+h+3)[:,None],phase(date).astype(int)[None,:])
    valid=date[None,:]<=(t-GAP)[:,None]
    r=season&ref
    k=r.sum(axis=1)
    extra=season&valid&~ref
    n=extra.sum(axis=1)
    local=(r@z)/np.maximum(1,k)
    rolling=(15*local+extra@z)/(15+n)
    primary=logit(rolling.clip(.01,.99))
    old=date<E
    historic=season&old
    modern=season&~old&valid
    before=(historic@z+2)/(historic.sum(axis=1)+10)
    after=(modern@z+15*before)/(modern.sum(axis=1)+15)
    other=~season&valid&~old
    old_out=(~season&old)
    expected=(old_out@z+3)/(old_out.sum(axis=1)+15)
    shift=(other@z+20*expected)/(other.sum(axis=1)+20)
    mean=(r@ratio)/np.maximum(1,k)
    sd=np.sqrt(np.maximum(0,(r@(ratio**2))/np.maximum(1,k)-mean**2))
    new=valid&~old
    global_new=(new@z+4)/(new.sum(axis=1)+20)
    global_old=(z[old].sum()+4)/(old.sum()+20)
    F=np.column_stack((np.ones(len(t)),primary,logit(before)-primary,logit(after)-primary,
                       logit(shift)-logit(expected),np.log((mean+.05)/.8),
                       np.full(len(t),np.log((p50/p80+.05)/.8)),np.log1p(k)-4,
                       np.log1p(n)-2,np.full(len(t),logit(global_old)-logit(.2)),
                       sd,logit(global_new)-logit(.2)))
    last=date[np.searchsorted(date,t-GAP,side='right')-1]
    return k>=12,p80,rolling,np.clip(F,-4,4),last


def make():
    WORK.mkdir(parents=True,exist_ok=True)
    lakes=json.loads((DATA/'AlgaDoc-lakes.json').read_text())
    arrays={14:[],30:[]}
    with zipfile.ZipFile(DATA/'AlgaDoc-water.zip')as z,zipfile.ZipFile(pinned_power())as wx:
        for i in sorted(z.namelist(),key=int):
            a=load(z,i)
            if (a[:,0]<B).sum()<60:continue
            block,g=tile(lakes[i])
            stamp,raw=None,None
            if f'{i}.npz' in wx.NameToInfo:
                meta,raw=station(io.BytesIO(wx.read(i+'.npz')))
                if max(abs(meta['point'][j]-lakes[i][1-j]) for j in (0,1))>=.002:raise ValueError(i)
                stamp=day(meta['start'])
            for h in (14,30):
                t=np.arange(day('2021-01-03'),END-h-6,7)
                mask=((t+h+6<TEST)&(g!=2))|((t>=TEST)&(g!=1))
                t=t[mask]
                y,n=bounds(a,t,h)
                use=n>0
                if not use.any():continue
                t,y,n=t[use],y[use],n[use]
                r=features(a,t,h)
                if r is None:continue
                keep,p80,p0,x,last=r
                if not keep.any():continue
                w=np.full((len(t),len(TERMS)),np.nan) if raw is None else contrasts(raw,stamp,t).round(5)
                split=np.where(t<TEST,g,2+(g==2))
                arr=np.column_stack((np.full(len(t),int(i)),np.full(len(t),block),split,t,n,y>p80,p0,last,x,w))
                arrays[h].append(arr[keep])
    for h,parts in arrays.items():
        a=np.vstack(parts)
        if np.any(a[:,7]>a[:,3]-GAP) or not np.isfinite(a[:,:-len(TERMS)]).all():raise ValueError('input')
        if np.intersect1d(a[a[:,2]==0,1],a[np.isin(a[:,2],[1,3]),1]).size:raise ValueError('tile leakage')
        if np.max(a[a[:,2]<2,3]+h+6)>=np.min(a[a[:,2]>=2,3]):raise ValueError('time leakage')
        np.save(WORK/f'AlgaDoc-{h}.npy',a,allow_pickle=False)
        print(h,a.shape)


def fit(a):
    z=a[(a[:,2]==0)&(a[:,4]>=2)]
    x,y,b=z[:,WIDTH:],z[:,5],logit(z[:,6].clip(.01,.99))
    _,ix,n=np.unique(z[:,0],return_inverse=True,return_counts=True)
    w=np.minimum(1,20/n[ix])
    def fun(c):
        pred=b+x@c
        loss=w@(np.logaddexp(0,pred)-y*pred)+PENALTY/2*(c@c)
        grad=x.T@((expit(pred)-y)*w)+PENALTY*c
        return loss,grad
    r=minimize(fun,np.zeros(x.shape[1]),jac=True,method='L-BFGS-B',options={'ftol':1e-12,'maxiter':400})
    if not r.success or np.max(abs(r.jac))>.02:raise ValueError(r.message)
    return r.x


def predict(a,c):
    return expit(logit(a[:,6].clip(.01,.99))+a[:,WIDTH:WIDTH+len(c)]@c)


def report(z,p,q):
    i,b,_,_,_,y=z[:,:6].T
    err=(y-p)**2-(y-q)**2
    ids,pos=np.unique(i,return_inverse=True)
    cells,loc=np.unique(b,return_inverse=True)
    mean=np.bincount(pos,weights=err)/np.bincount(pos)
    cell_id=np.zeros(len(ids),int)
    cell_id[pos]=loc
    if not np.array_equal(cell_id[pos],loc):raise ValueError('lake changed tile')
    block=np.bincount(cell_id,weights=mean)/np.bincount(cell_id)
    rng=np.random.default_rng(28627)
    ci=np.percentile(rng.choice(block,(4000,len(block))).mean(axis=1),[2.5,97.5])
    def metrics(a):
        return dict(brier=float(np.mean((y-a)**2)),auc=float(roc_auc_score(y,a)) if np.ptp(y)>0 else None,
                    mean=float(np.mean(a)),calibration_error=float(np.mean(a-y)))
    return dict(rows=len(i),lakes=len(ids),tiles=len(cells),events=int(y.sum()),observed=float(y.mean()),
                baseline=metrics(p),candidate=metrics(q),gain=float(err.mean()),equal_lake_gain=float(mean.mean()),
                equal_tile_gain=float(block.mean()),tile_ci95=ci.tolist())


def compare(a,p,q):
    views={}
    fail=[]
    for s in (1,2,3):
        for sub in (['all']if s==1 else ['all','season','one_or_more']):
            mask=(a[:,2]==s)&(a[:,4]>=(1 if sub=='one_or_more' else 2))
            if sub=='season':mask&=circular(phase(a[:,3]),phase(CENTER))
            name=REGIMES[s]+'_'+sub
            v=report(a[mask],p[mask],q[mask])
            views[name]=v
            if v['lakes']<15 or v['gain']<=0:fail.append(name+'_support_or_brier')
            if sub!='one_or_more' and (v['candidate']['auc'] is None or v['candidate']['auc']<v['baseline']['auc']):fail.append(name+'_auc')
            if s==3 and sub=='all' and v['tile_ci95'][0]<=0:fail.append('geography_tile_ci')
    return dict(checks=views,reasons=fail,retrospective_pass=not fail)


def run():
    output=dict(lead={},columns=HEADER+COLUMNS+TERMS,gap=GAP,penalty=PENALTY,production=False)
    output['checksums']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (Path(__file__),HERE/'AlgaDoc-protocol.md',DATA/'AlgaDoc-lakes.json',DATA/'AlgaDoc-water.zip' )}
    output['checksums']['AlgaDoc-POWER.zip']=POWER_SHA
    for h in (14,30):
        z=np.load(WORK/f'AlgaDoc-{h}.npy',allow_pickle=False)
        core=z[:,:-len(TERMS)]
        full=z[np.isfinite(z).all(axis=1)]
        c=fit(core)
        w=fit(full)
        main=compare(core,core[:,6],predict(core,c))
        meteo=compare(full,full[:,6],predict(full,w))
        increment=compare(full,predict(full,c),predict(full,w))
        meteo['combined_pass']=main['retrospective_pass'] and meteo['retrospective_pass'] and increment['retrospective_pass']
        def stats(x):
            m=x[(x[:,2]==0)&(x[:,4]>=2)]
            return dict(rows=len(m),lakes=len(set(m[:,0])),tiles=len(set(m[:,1])))
        output['lead'][h]=dict(core=dict(coefficients=c.tolist(),training=stats(core),**main),
                               with_weather=dict(coefficients=w.tolist(),training=stats(full),**meteo),weather_increment=increment)
        for key in ('core','with_weather','weather_increment'):
            entry=output['lead'][h][key]
            print(h,key,entry['reasons'])
            for group in ('time_all','geography_all','geography_season'):
                r=entry['checks'][group]
                print(group,r['rows'],r['lakes'],*(round(r[m][n],5)for n in ('brier','auc')for m in ('baseline','candidate')),np.round(r['tile_ci95'],5))
    (HERE/'AlgaDoc-scores.json').write_text(json.dumps(output,allow_nan=False,indent=1)+'\n')


if __name__=='__main__':
    make()
    run()
