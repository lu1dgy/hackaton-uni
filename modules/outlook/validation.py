"""Stronger rolling comparison and geographic cross-fitting of the weather ablation."""
import json,hashlib,gzip,zipfile
import numpy as np
from .train import (CACHE,DATA,day,HORIZONS,WX,NAMES,STATIC,add_weather,metrics,
                    LogisticRegression,HistGradientBoostingClassifier)
from .forecast import read

def scores(model,X):
    total=np.full(len(X),model['base'])
    def add(tree,j,k):
        r=tree[j]
        if len(r)==1:
            total[k]+=r[0]
            return
        f,t,l,right,m=r
        data=X[k,f]
        left=np.where(np.isnan(data),bool(m),data.astype(float)<=t)
        if left.any(): add(tree,l,k[left])
        if not left.all():add(tree,right,k[~left])
    for tree in model['trees']:add(tree,0,np.arange(len(X)))
    return 1/(1+np.exp(-model['intercept']-model['slope']*total))

def check(m,h):
    a=m[(m[:,2]==h)&(m[:,1]>=day('2021-01-01'))]
    lake_stats={}
    report={}
    for mode in ('season','recent'):
        f=read('water-models')[mode+str(h)]
        pred=scores(f,a[:,6:])
        seas=a[:,6+NAMES.index('recent_season_rate')]
        mask=(np.isfinite(a[:,6+NAMES.index('chl_ratio')])) if mode=='recent' else np.ones(len(a),bool)
        for section,idx in [('geographic',a[:,3]==1),('temporal',a[:,3]==0),('kinneret',a[:,0]==1414)]:
            k=mask&idx
            z=metrics(a[k,5],pred[k],seas[k],a[k,0])
            report[mode+'_'+section]=z
            if mode=='season':
                report['rolling_'+section]=metrics(a[k,5],seas[k],seas[k],a[k,0])
            print(h,mode,section,'model',round(z['brier'],5),'rolling',round(z['season_brier'],5),'skill',round(z['skill'],4))
        for i in np.unique(a[mask,0]):
            k=mask&(a[:,0]==i)
            n=int(k.sum())
            if n<12:continue
            y=a[k,5].astype(float)
            b0=float(((y-seas[k])**2).mean())
            if b0==0:continue
            b=float(((y-pred[k])**2).mean())
            lake_stats.setdefault(int(i),{})[mode+str(h)]=dict(n=n,positives=int(y.sum()),brier=round(b,5),
                     rolling=round(b0,5),skill=round(1-b/b0,5),geographic=bool(a[k,3][0]))
    return report,lake_stats

def ablate(m,h):
    a=m[(m[:,2]==h)&(np.isfinite(m[:,-len(WX):]).all(axis=1))]
    ids,times,y=a[:,0],a[:,1],a[:,5]
    test=times>=day('2021-01-01')
    def fold(x):
        lat,lon=x[8:10]
        tile=f'{int((float(lat)+90)//5)}:{int((float(lon)+180)//5)}'
        return int(hashlib.sha256(tile.encode()).hexdigest()[:8],16)%5
    group=np.array([fold(x) for x in a])
    p=np.full((len(a),2),np.nan)
    for j in range(5):
        fit=(group!=j)&(times<day('2020-01-01'))
        cal=(group!=j)&(times>=day('2020-01-01'))&~test
        hold=(group==j)&test
        for k,features in enumerate([STATIC,STATIC+WX]):
            X=a[:,[6+NAMES.index(f) for f in features]]
            clf=HistGradientBoostingClassifier(learning_rate=.075,max_iter=55,max_leaf_nodes=7,min_samples_leaf=40,l2_regularization=4,early_stopping=False,random_state=17)
            clf.fit(X[fit],y[fit])
            z=clf.decision_function(X).reshape(-1,1)
            lr=LogisticRegression(C=30).fit(z[cal],y[cal])
            p[hold,k]=lr.predict_proba(z[hold])[:,1]
    result=metrics(y[test],p[test,1],p[test,0],ids[test])
    result['without_weather_brier']=result.pop('season_brier')
    result['through_year']=2022
    print('ERA5',h,result['n'],result['lakes'],result['brier'],result['without_weather_brier'],result['skill'])
    return result

def run():
    m=np.load(CACHE/'matrix.npy')
    ids=add_weather(m)
    report={}
    lakes={}
    with zipfile.ZipFile(DATA/'AlgaDoc-ERA5.zip','w',compression=zipfile.ZIP_DEFLATED) as output:
        for i in ids:
            b=gzip.decompress((CACHE/f'era5/{i}.json.gz').read_bytes())
            output.writestr(str(i)+'.json',b)
    for h in HORIZONS:
        res,local=check(m,h)
        for i,v in local.items():lakes.setdefault(i,{}).update(v)
        report[h]=dict(**res,era5=ablate(m,h))
    (DATA/'AlgaDoc-benchmarks.json').write_text(json.dumps(report,indent=1,allow_nan=False))
    (DATA/'AlgaDoc-local-scores.json.gz').write_bytes(gzip.compress(json.dumps(lakes,separators=(',',':'),allow_nan=False).encode(),mtime=0))
if __name__=='__main__':run()
