"""Historic transfer stress test with a delayed seasonal archive. See AlgaDoc-lag-test.md."""
import json,hashlib,gzip
from collections import Counter
import numpy as np
from sklearn.linear_model import LogisticRegression
from .forecast import archive,load,read,DATA,day,iso
from .features import NAMES,build,START,HORIZONS,bounds
from .train import metrics
from .prepare import held
from .fresh import olci
from .updated import vector
GAP=1458
INPUT=DATA.parent/'reference/AlgaDoc-OLCI-lag-inputs.json.gz'
END=day('2023-01-01')

def freeze():
    if INPUT.exists():return
    rows={}
    for k,a in olci()[0].items():
        b=a[(a[:,0]<END)&(a[:,1]>=np.maximum(3,.25*a[:,2]))&(a[:,3]>=.01)&(a[:,3]<=300)]
        if len(b) and k in read('lakes'):
            rows[k]=b.tolist()
    raw=json.dumps(rows,allow_nan=False,sort_keys=True,separators=(',',':')).encode()
    INPUT.write_bytes(gzip.compress(raw,mtime=0))

def collect():
    out={h:[] for h in HORIZONS}
    for k,entries in json.loads(gzip.decompress(INPUT.read_bytes())).items():
        b=np.array(entries)
        a=load(archive(),k)
        if len(a)<60:continue
        meta=read('lakes')[k]
        lat,lon=meta[:2]
        block=int((lat+90)//5)*100+int((lon+180)//5)
        hold=held(lat,lon)
        for h in HORIZONS:
            t=np.arange(START,END-h-6,7)
            j=np.searchsorted(b[:,0],t-3,side='right')-1
            ok=(j>=0)&(t-b[j,0]<=30)
            t,j=t[ok],j[ok]
            y,n=bounds(a,t,h)
            for v in np.flatnonzero(n):
                d=t[v]
                cutoff=max(START-1,d-GAP)
                r=build(a[a[:,0]<=cutoff],meta,[d],h)
                if not r or not r[1][0]:continue
                sample=b[j[v]]
                assert d-30<=sample[0]<=d-3 and cutoff<d
                features=dict(zip(NAMES,r[0][0]))
                x=vector('olci',features,d-sample[0],sample[3],sample[4],sample[6])
                x=x[:3]+[(d-sample[0]-16)/14,sample[1]/sample[2]]+x[3:]
                out[h].append([int(k),d,block,hold,n[v],y[v]>r[2],sample[0],features['recent_season_rate'],*x])
    return out

def interval(delta,blocks):
    uniq,ix=np.unique(blocks,return_inverse=True)
    gains=np.bincount(ix,weights=delta)/np.bincount(ix)
    boot=np.random.default_rng(1458).choice(gains,(3000,len(uniq))).mean(axis=1)
    return np.percentile(boot,[2.5,97.5]).tolist()

def evaluate(rows,h,locked=None):
    data=np.array(rows)
    i,d,tile,geo,days,y,sample,base=data[:,:8].T
    x=data[:,8:]
    fit=(d+h+6<day('2021-01-01'))&(geo==0)
    dev=(d>=day('2021-01-01'))&(d+h+6<day('2022-01-01'))&(geo==0)
    test=(d>=day('2022-01-01'))&(geo==0)
    region=(d>=day('2022-01-01'))&(geo==1)
    assert not set(tile[fit|dev|test])&set(tile[region])
    assert (d[fit]+h+6).max()<d[dev].min() and (d[dev]+h+6).max()<d[region|test].min()
    assert len(set(zip(i,d)))==len(i)
    if locked is None:
        model=LogisticRegression(C=.1,max_iter=500).fit(x[fit],y[fit])
        p=model.predict_proba(x)[:,1]
        out=dict(training=int(fit.sum()),train_lakes=len(set(i[fit])),train_inputs=len(set(zip(i[fit],sample[fit]))),
                 weights=model.coef_[0].tolist(),intercept=model.intercept_[0],failures=[])
    else:
        from .updated import infer
        # The transfer model predates the two acquisition covariates in the lag experiment.
        original=np.delete(x,[3,4],axis=1)
        assert original.shape[1]==len(locked['weights'])==8
        p=np.array([infer(locked,row) for row in original])
        out=dict(training=locked['train'],train_lakes=locked['train_lakes'],train_inputs=locked['train_days'],
                 weights=locked['weights'],intercept=locked['intercept'],failures=[])
    ctrl=LogisticRegression(C=.1,max_iter=500).fit(x[fit,:5],y[fit])
    control=ctrl.predict_proba(x[:,:5])[:,1]
    for name,k in [('development',dev),('time',test),('geographic',region),('two_days',(test|region)&(days>=2))]:
        if not k.any():out['failures'].append(name+'_empty');continue
        result=metrics(y[k],p[k],base[k],i[k])
        err=(y[k]-p[k])**2
        result.update(control_brier=float(np.mean((y[k]-control[k])**2)),blocks=len(set(tile[k])),
            first=iso(d[k].min()),last=iso(d[k].max()),inputs=len(set(zip(i[k],sample[k]))),
            vs_season=interval((y[k]-base[k])**2-err,tile[k]),
            vs_control=interval((y[k]-control[k])**2-err,tile[k]))
        if result['lakes']<20 or result['blocks']<8:out['failures'].append(name+'_support')
        if result['brier']>=result['season_brier']:out['failures'].append(name+'_season')
        if result['brier']>=result['control_brier']:out['failures'].append(name+'_control')
        if name=='geographic':
            for label in ('vs_season','vs_control'):
                if result[label][0]<=0:out['failures'].append(name+'_'+label+'_CI')
        out[name]=result
    out['passed']=not out['failures']
    return out

def run(transfer=None):
    freeze()
    if transfer is None:
        transfer=read('transfer')
    out=dict(cci_gap=GAP,input_sha256=hashlib.sha256(INPUT.read_bytes()).hexdigest(),
             sources='Copernicus Sentinel-3 OLCI WFR, ESA Lakes_cci v2.1, HydroLAKES. Historical simulation.',operational=False)
    for h,rows in collect().items():
        r=out[str(h)]=evaluate(rows,h)
        spec=transfer[str(h)]['olci']
        if spec.get('weights'):
            locked=r['locked_transfer']=evaluate(rows,h,spec)
            spec['short_gap_passed']=spec.get('short_gap_passed',spec['enabled'])
            spec['archive_gap_passed']=locked['passed']
            spec['enabled']=bool(spec['short_gap_passed'] and spec['archive_gap_passed'])
            print('locked',h,locked['failures'],locked.get('geographic',{}).get('brier'))
        else:spec['enabled']=False
        print(h,r['training'],r['train_lakes'],r['failures'])
        for key in ('development','time','geographic','two_days'):
            print(key,{k:r[key][k] for k in ('n','lakes','brier','season_brier','control_brier','vs_control')})
    (DATA/'AlgaDoc-lag-test.json').write_text(json.dumps(out,allow_nan=False,indent=1))
if __name__=='__main__':run()
