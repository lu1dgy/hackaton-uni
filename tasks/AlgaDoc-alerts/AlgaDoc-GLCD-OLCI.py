"""AlgaDoc. Paired OLCI models on the GLCD weekly target, with delayed metadata."""
import csv, gzip, hashlib, io, json, os, subprocess, sys, time, zipfile
from pathlib import Path
import numpy as np
from scipy.special import expit
from sklearn.metrics import roc_auc_score,average_precision_score
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT))
from modules.outlook.archive import day,iso
from modules.outlook.prepare import held
from modules.outlook.features import bounds
from modules.outlook.modelfeatures import build,SEASON
from modules.outlook.fresh import olci
from modules.outlook.updated import infer

REV='7452cd2b12e469f27488fba0aba659695e17cff1'
PREFIX='AlgaDoc-GLCD-OLCI'
SENSOR=HERE/(PREFIX+'-scenes.json.gz')
CONTROL=SEASON+['age','coverage']
WATER=['log_chl','relative_sd','log_tsm','age_times_log_chl']
def digest(data):return hashlib.sha256(data).hexdigest()
def source(name):
    return subprocess.check_output(['git','show',REV+':modules/outlook/data/AlgaDoc-'+name],cwd=ROOT)


def frozen():
    if not SENSOR.exists():
        os.environ['ALGADOC_ARCHIVE_CUTOFF_NS']=str(time.time_ns()-2_000_000_000)
        _,_,cases=olci()
        records={}
        for key,dates in cases.items():
            rows=[]
            for d,(scene,v) in sorted(dates.items()):
                t,n,total,chla,sd,median,tsm,*_=v
                if (day('2017-12-01')<=t<day('2025-01-01') and n>=max(3,.25*total) and
                    .01<=chla<=300 and tsm>0 and sd>=0 and np.isfinite(v).all()):
                    assert t==d and scene.startswith(('S3A_OL_2','S3B_OL_2'))
                    rows.append([int(t),int(n),int(total),chla,sd,tsm,scene])
            if rows:records[key]=rows
        raw=dict(credit='Contains modified Copernicus Sentinel-3 data, 2017–2024. OLCI Level 2 WFR.',
            fields=['day_since_2000','valid','sampled','chl_nn','sd','tsm_nn','scene'],data=records)
        assert day('2000-01-01')==0
        SENSOR.write_bytes(gzip.compress(json.dumps(raw,sort_keys=True,separators=(',',':'),allow_nan=False).encode(),mtime=0))
    return json.loads(gzip.decompress(SENSOR.read_bytes()))['data']


def prepare():
    entries=frozen()
    raw={name:source(name) for name in ('GLCD.zip','lakes.json','more-lakes.json.gz')}
    sites={**json.loads(raw['lakes.json']),**json.loads(gzip.decompress(raw['more-lakes.json.gz']))}
    z=zipfile.ZipFile(io.BytesIO(raw['GLCD.zip']))
    out={14:[],30:[]}
    for key in sorted(set(entries)&set(z.namelist()),key=int):
        a=np.frombuffer(z.read(key),'<f4').reshape(3,-1).T.astype(float)
        b=np.array([v[:-1] for v in entries[key]],float)
        assert (np.diff(a[:,0])>0).all() and (np.diff(b[:,0])>0).all()
        assert np.isfinite(a).all() and np.isfinite(b).all() and (a[:,1:]>=0).all()
        coords=sites[key][:2]
        lat,lon=coords
        tile=int((lat+90)//5)*100+int((lon+180)//5)
        for h in out:
            for year in range(2018,2025):
                # The 2023 replay can only see GLCD through Dec 2021.
                limit=day(f'{year-1}-01-01')
                last=day(f'{2022 if year<=2021 else 2023 if year==2022 else 2025}-01-01')
                issues=np.arange(day('2018-01-01'),last-h-6,7)
                issues=issues[(issues>=day(f'{year}-01-01'))&(issues<day(f'{year+1}-01-01'))]
                j=np.searchsorted(b[:,0],issues-3,side='right')-1
                ok=(j>=0)&(issues-b[j,0]<=30)
                d,j=issues[ok],j[ok]
                if not len(d):continue
                target,n=bounds(a,d,h)
                result=build(a[a[:,0]<limit],coords,d,h)
                if result is None:continue
                x,support,p80,_=result
                for v in np.flatnonzero(support&(n>0)):
                    t,used,total,chl,sd,tsm=b[j[v]]
                    age=d[v]-t
                    assert 3<=age<=30 and limit<=d[v] and d[v]+h+6<last
                    assert np.median(a[(a[:,0]>=d[v]+h)&(a[:,0]<d[v]+h+7),1])==target[v]
                    predictors=x[v,:len(SEASON)].tolist()+[age,used/total,np.log(chl),sd/chl,np.log(tsm),age*np.log(chl)]
                    out[h].append([int(key),tile,held(lat,lon),d[v],t,n[v],target[v]>p80,year,*predictors])
    return out,{k:digest(v) for k,v in raw.items()}


def model(x,y,idx):
    s=StandardScaler().fit(x[idx])
    fitted=LogisticRegression(C=.1,max_iter=1000,tol=1e-8).fit(s.transform(x[idx]),y[idx])
    assert fitted.n_iter_[0]<1000
    w=fitted.coef_[0]/s.scale_
    result=dict(intercept=float(fitted.intercept_[0]-s.mean_@w),weights=w.tolist())
    prob=expit(x@w+result['intercept'])
    assert np.allclose(prob,fitted.predict_proba(s.transform(x))[:,1],atol=1e-10,rtol=0)
    assert max(abs(infer(result,row)-p) for row,p in zip(x,prob))<1e-10
    return result,prob


def interval(loss,blocks):
    unique,inv=np.unique(blocks,return_inverse=True)
    a=np.bincount(inv,weights=loss)/np.bincount(inv)
    dist=np.random.default_rng(20261228).choice(a,(4000,len(a))).mean(axis=1)
    return dict(equal_cell_gain=float(a.mean()),ci95=np.percentile(dist,[2.5,97.5]).tolist())


def evaluate(rows,h):
    m=np.array(rows,float)
    assert np.isfinite(m).all() and len(set(zip(m[:,0],m[:,3])))==len(m)
    lake,cell,geo,d,obs,n,y,yr=m[:,:8].T
    X=m[:,8:]
    valid=(yr==2022)&(geo==0)
    training=(yr<=2021)&(geo==0)
    recent=yr>=2023
    heldout=recent&(geo==1)
    assert not set(cell[training])&set(cell[heldout])
    assert (d[training]+h+6).max()<d[valid].min() and (d[valid]+h+6).max()<d[recent].min()
    assert (d-obs>=3).all() and (d-obs<=30).all()
    spec,water=model(X,y,training)
    control,without=model(X[:,:len(CONTROL)],y,training)
    season=X[:,SEASON.index('recent_season_p')]
    result=dict(lead=h,train=int(training.sum()),train_lakes=len(set(lake[training])),water=spec,control=control,
        failures=[],subsets={})
    for name,k in [('development',valid),('time',recent&(geo==0)),('geographic',heldout),
                   ('two_days',recent&(n>=2)),('geographic_two_days',heldout&(n>=2))]:
        blocks=cell[k]
        base=dict(n=int(k.sum()),lakes=len(set(lake[k])),events=int(y[k].sum()),cells=len(set(blocks)),
            inputs=len(set(zip(lake[k],obs[k]))),first=iso(d[k].min()),last=iso(d[k].max()))
        losses={}
        for key,p in [('season',season),('control',without),('water',water)]:
            losses[key]=loss=(y[k]-p[k])**2
            base[key]=dict(brier=float(loss.mean()),auc=float(roc_auc_score(y[k],p[k])),ap=float(average_precision_score(y[k],p[k])))
        if base['lakes']<20 or base['cells']<8:result['failures'].append(name+'_support')
        for key in ['season','control']:
            b=base['vs_'+key]=interval(losses[key]-losses['water'],blocks)
            if base['water']['brier']>=base[key]['brier']:result['failures'].append(name+'_'+key)
            if name.startswith('geographic') and b['ci95'][0]<=0:result['failures'].append(name+'_'+key+'_CI')
        result['subsets'][name]=base
        print(h,name,base['n'],base['lakes'],*[round(base[key]['brier'],6)for key in ['season','control','water']],base['vs_control']['ci95'],flush=True)
    result['passed']=not result['failures']
    print(h,result['failures'])
    return result


def main():
    rows,inputs=prepare()
    target=HERE/(PREFIX+'.json')
    report=dict(revision=REV,sources=inputs,scenes_sha256=digest(SENSOR.read_bytes()),
                protocol_sha256=digest((HERE/(PREFIX+'.md')).read_bytes()),script_sha256=digest(Path(__file__).read_bytes()),
                columns=CONTROL+WATER,live=False,runs=[evaluate(data,h) for h,data in rows.items()])
    target.write_text(json.dumps(report,indent=1,sort_keys=True,allow_nan=False)+'\n')


if __name__=='__main__':main()
