"""Fit independent horizons, calibrate on 2020, score untouched space/time blocks."""
import gzip,json,sys
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score,average_precision_score
from .archive import DATA,CACHE,day
from .features import STATIC,THERMAL,DYNAMIC,WX,NAMES,HORIZONS,weather_array
from .score import predict

MODES={'optical':STATIC+['chl_ratio','temp_age'],'season':STATIC,'thermal':STATIC+THERMAL,'recent':STATIC+THERMAL+DYNAMIC,'weather':STATIC+WX}
def metrics(y,p,base,ids):
    err=(y-p)**2
    ref=(y-base)**2
    delta=ref-err
    uid,ix=np.unique(ids,return_inverse=True)
    per_lake=np.bincount(ix,weights=delta)/np.bincount(ix)
    boots=np.random.default_rng(136).choice(per_lake,(1000,len(uid))).mean(axis=1)
    bins=[]
    for i in range(10):
        sel=((p>=i/10)&(p<(i+1)/10))
        if sel.any(): bins.append([i*10,int(sel.sum()),float(p[sel].mean()),float(y[sel].mean())])
    return dict(n=len(y),lakes=len(uid),positives=int(y.sum()),rate=float(y.mean()),mean_p=float(p.mean()),
                auc=float(roc_auc_score(y,p)) if len(set(y))>1 else None,
                ap=float(average_precision_score(y,p)) if y.sum() else None,
                brier=float(err.mean()),season_brier=float(ref.mean()),skill=float(1-err.mean()/ref.mean()) if ref.mean()>0 else None,
                macro_brier_gain=float(per_lake.mean()),lake_ci95=np.percentile(boots,[2.5,97.5]).tolist(),reliability=bins)
def pack(clf,cal,names):
    trees=[]
    for t in clf._predictors:
        nodes=[]
        for r in t[0].nodes:
            nodes.append([float(r['value'])] if r['is_leaf'] else [int(r['feature_idx']),float(r['num_threshold']),int(r['left']),int(r['right']),int(r['missing_go_to_left'])])
        trees.append(nodes)
    return dict(features=names,base=float(clf._baseline_prediction[0,0]),slope=float(cal.coef_[0,0]),intercept=float(cal.intercept_[0]),trees=trees)

def add_weather(m):
    ids=m[:,0]
    files=sorted((CACHE/'era5').glob('*.json.gz'))
    for f in files:
        idx=ids==int(f.name.split('.')[0])
        if idx.any():
            m[idx,-len(WX):]=weather_array(json.loads(gzip.decompress(f.read_bytes()))['daily'],m[idx,1].astype(int))
    return [int(f.name.split('.')[0]) for f in files]

def fit(m,mode,h):
    names=MODES[mode]
    idx=[NAMES.index(f) for f in names]
    a=m[m[:,2]==h]
    if mode=='weather': a=a[np.isfinite(a[:,-len(WX):]).all(axis=1)]
    if mode in ('recent','thermal','optical'): a=a[np.isfinite(a[:,6+len(STATIC)])]
    ids,date,_,hold,nobs,y=a[:,:6].T
    X=a[:,6:][:,idx]
    train=(date<day('2020-01-01'))&(hold==0)
    cal=(date>=day('2020-01-01'))&(date<day('2021-01-01'))&(hold==0)
    test=date>=day('2021-01-01')
    model=HistGradientBoostingClassifier(learning_rate=.075,max_iter=85 if mode!='weather' else 55,
        max_leaf_nodes=15 if mode!='weather' else 7,min_samples_leaf=85 if mode!='weather' else 40,
        l2_regularization=4,early_stopping=False,random_state=17)
    model.fit(X[train],y[train])
    z=model.decision_function(X).reshape(-1,1)
    adjust=LogisticRegression(C=30).fit(z[cal],y[cal])
    p=adjust.predict_proba(z)[:,1]
    export=pack(model,adjust,names)
    for j in np.linspace(0,len(y)-1,min(len(y),100),dtype=int):
        assert abs(predict(export,dict(zip(names,X[j])))-p[j])<1e-7
    base=a[:,6+NAMES.index('season_rate')]
    prev=a[:,6+NAMES.index('chl_ratio')]
    split=dict(fit=train,calibration=cal,time=test&(hold==0),space_time=test&(hold==1),
               stricter=test&(hold==1)&(nobs>=2),after_low=test&(hold==1)&(prev<=1),
               kinneret=test&(ids==1414))
    res={}
    initial=LogisticRegression().fit((prev[train]>1).reshape(-1,1),y[train])
    for key,k in split.items():
        if not k.any(): continue
        if key=='fit': res[key]=dict(n=int(k.sum()),lakes=len(set(ids[k])));continue
        result=metrics(y[k],p[k],base[k],ids[k])
        pp=initial.predict_proba((prev[k]>1).reshape(-1,1))[:,1]
        pp=np.where(np.isfinite(prev[k]),pp,base[k])
        result['persistence_brier']=float(np.mean((y[k]-pp)**2))
        if key in ('time','space_time','kinneret'):
            print(mode,h,key,result['lakes'],result['n'],*[round(result[x] or 0,4) for x in ('rate','auc','brier','season_brier','skill')])
        res[key]=result
    return export,res

def run(weather=False,optical=False):
    m=np.load(CACHE/'matrix.npy')
    models={}
    scores={}
    if weather: scores['weather_ids']=add_weather(m)
    for h in HORIZONS:
        for mode in MODES:
            if optical!=(mode=='optical') or weather!=(mode=='weather'):continue
            models[f'{mode}{h}'],scores[f'{mode}{h}']=fit(m,mode,h)
    name='optical' if optical else 'weather' if weather else 'water'
    (DATA/f'AlgaDoc-{name}-models.json.gz').write_bytes(gzip.compress(json.dumps(models,separators=(',',':'),allow_nan=False).encode(),mtime=0))
    (DATA/f'AlgaDoc-{name}-scores.json').write_text(json.dumps(scores,indent=1,allow_nan=False))
if __name__=='__main__':run('--weather' in sys.argv,'--optical' in sys.argv)
