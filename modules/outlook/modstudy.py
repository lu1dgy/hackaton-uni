"""Independent GLCD250-MOD target. Temporal validation through December 2024."""
import io,json,zipfile,sys,gzip
from collections import defaultdict
import numpy as np
from .fresh import glcd
from .archive import DATA,CACHE,day,iso
from .features import HORIZONS,bounds
from .modelfeatures import SEASON,RECENT,POWER,NAMES,build,meteorology
from .forecast import read
from .field import save
from .prepare import held
from .extend import export
from .power import station
from .train import LogisticRegression,HistGradientBoostingClassifier,metrics,pack,predict
from .validation import scores
from .spatial import utc
from . import power

def prepare():
    obs,_=glcd()
    ext=export(obs)
    all_coord=dict(read('lakes'))
    all_coord.update({k:v['meta']for k,v in ext.items()})
    refs={}
    dest=CACHE/'glcd-matrix-ref16'
    dest.mkdir(exist_ok=True)
    blocks=[]
    with zipfile.ZipFile(DATA/'AlgaDoc-POWER.zip')as weather, zipfile.ZipFile(DATA/'AlgaDoc-GLCD.zip','w',compression=zipfile.ZIP_DEFLATED,compresslevel=4)as z:
        for i,b in obs.items():
            if i not in all_coord:continue
            meta=all_coord[i]
            a=b[:,[0,3,4]].astype('f4').astype(float)
            if len(a)<60:continue
            z.writestr(i,a.astype('<f4').T.tobytes())
            refs[i]=[len(a),iso(a[0,0]),iso(a[-1,0])]
            local=dest/(i+'.npy')
            if not local.exists():
                pieces=[]
                for h in HORIZONS:
                    times=np.arange(day('2017-01-01'),day('2025-01-01')-h-6,7)
                    end=times+h+6
                    y,n=bounds(a,times,h)
                    keep=(n>0)&((end<day('2022-01-01'))|((times>=day('2022-01-01'))&(end<day('2023-01-01')))|(times>=day('2023-01-01')))
                    r=build(a,meta,times[keep],h) if keep.any() else None
                    if not r:continue
                    X,ok,p80,_=r
                    table=np.column_stack([np.full(len(X),int(i)),times[keep],np.full(len(X),h),np.full(len(X),held(*meta[:2])),n[keep],y[keep]>p80,X])
                    pieces.append(table[ok].astype('f4'))
                if not pieces:continue
                data=np.concatenate(pieces)
                np.save(local,data,allow_pickle=False)
            else:data=np.load(local,allow_pickle=False)
            if not len(data):continue
            f=f'{i}.npz'
            if f in weather.NameToInfo:
                attrs,values=station(io.BytesIO(weather.read(f)))
                data[:,-len(POWER):]=meteorology(day(attrs['start']),values,data[:,1])
            blocks.append(data)
            if len(blocks)%150==0:print('prepared',len(blocks))
    save('GLCD-archive',refs)
    m=np.concatenate(blocks)
    np.save(CACHE/'modstudy.npy',m,allow_pickle=False)
    print('sample',len(m),len(blocks))
    return m

def train(m,h,mode):
    names={'season':SEASON,'recent':SEASON+RECENT,'power':SEASON+POWER,'control':SEASON}[mode]
    a=m[m[:,2]==h]
    if mode=='recent':a=a[np.isfinite(a[:,6+len(SEASON)])]
    if mode in ('power','control'):a=a[np.isfinite(a[:,-len(POWER):]).all(axis=1)]
    ids,date,_,hold,days,y=a[:,:6].T
    fit=(date<day('2022-01-01'))&(hold==0)
    cal=(date>=day('2022-01-01'))&(date<day('2023-01-01'))&(hold==0)
    test=(date>=day('2023-01-01'))
    if min(fit.sum(),cal.sum(),test.sum())<200 or len(set(ids[fit]))<20 or len(set(y[cal]))<2:return None,None,None
    X=a[:,[6+NAMES.index(k) for k in names]]
    clf=HistGradientBoostingClassifier(max_iter=70,max_leaf_nodes=12,min_samples_leaf=65,learning_rate=.08,l2_regularization=8,random_state=518,early_stopping=False)
    clf.fit(X[fit],y[fit])
    raw=clf.decision_function(X)[:,None]
    lr=LogisticRegression(C=30).fit(raw[cal],y[cal])
    p=lr.predict_proba(raw)[:,1]
    artifact=pack(clf,lr,names)
    for j in np.linspace(0,len(X)-1,75,dtype=int):
        assert abs(p[j]-predict(artifact,dict(zip(names,X[j]))))<1e-7
    base=a[:,6+NAMES.index('recent_season_p')]
    report=dict(training=int(fit.sum()),train_lakes=len(set(ids[fit])),calibration=int(cal.sum()))
    for key,idx in [('time',test&(hold==0)),('space_time',test&(hold==1)),('stricter',test&(hold==1)&(days>=2)),('kinneret',test&(ids==1414))]:
        if idx.sum()>=5:report[key]=metrics(y[idx],p[idx],base[idx],ids[idx])
    print(mode,h,len(set(ids)),[(k,round(report[k]['skill'],4) if report[k].get('skill') is not None else None)for k in ['time','space_time','kinneret']if k in report])
    return artifact,report,(p,a)

def run():
    m=prepare()
    report={};arts={}
    for h in HORIZONS:
        predictions={}
        for mode in ('season','recent','control','power'):
            model,study,array=train(m,h,mode)
            if not model:continue
            key=mode+str(h)
            arts[key]=model;report[key]=study
            predictions[mode]=array
        if 'power' in predictions:
            control,c=predictions['control']
            p,a=predictions['power']
            assert np.array_equal(c[:,:6],a[:,:6])
            test=a[:,1]>=day('2023-01-01')
            model=report['power'+str(h)]
            for section,idx in [('time',test&(a[:,3]==0)),('space_time',test&(a[:,3]==1))]:
                if section not in model:continue
                result=metrics(a[idx,5],p[idx],control[idx],a[idx,0])
                model[section]['no_weather_brier']=result['season_brier']
                model[section]['weather_skill']=result['skill']
                model[section]['weather_ci95']=result['lake_ci95']
            model['enabled']=all((z:=model.get(section))and z['lakes']>=15 and (z.get('weather_skill')or 0)>0 and (z.get('skill')or 0)>0 for section in ('time','space_time'))
    (DATA/'AlgaDoc-GLCD-validation.json').write_text(json.dumps(report,indent=1,allow_nan=False))
    save('GLCD-models',arts)
if __name__=='__main__':run()
