"""Fill fixed-grid gaps for the previous December issue, then audit paired January targets."""
import concurrent.futures as cf
import datetime as dt,gzip,io,json,logging,sys,time,zipfile
from collections import Counter
import numpy as np
from .archive import DATA,day,iso
from .thermal import BASE,read_points,tiles,stac,process,write
from .forecast import read
from .prepare import held
from .aqua_model import inputs,target
from .updated import current,eligibility
from .power import station
ISSUE=day('2025-12-28')
LEADS=(14,30)

def collect():
    logging.disable(logging.ERROR)
    wanted=[iso(ISSUE-k) for k in range(9+7,31+7) if (ISSUE-k-day('2025-01-01'))%8==0]
    dates=wanted+[iso(target(ISSUE,h))for h in LEADS]
    assert dates==['2025-12-11','2025-12-03','2025-11-25','2026-01-09','2026-01-25']
    print(dates)
    data=tiles(read_points())
    def fill(pair):
        index,(key,sites)=pair
        if (BASE/'pause').exists():return
        try:
            cat=stac(key,sites)
            added=0
            for d in dates:
                path=BASE/'rows'/str(key[0])/f'{key[1]}_{d}.json'
                if d not in cat or path.exists() or (BASE/'pause').exists():continue
                obj=process(d,cat[d],sites)
                if not path.exists():write(path,obj);added+=1
            print(index,key,added)
        except Exception as e:
            print(index,key,type(e).__name__);time.sleep(2)
    with cf.ThreadPoolExecutor(2)as p:list(p.map(fill,enumerate(sorted(data.items(),key=lambda r:-len(r[1])))))

def check():
    from .aqua_trial import build,score
    from sklearn.linear_model import Ridge
    history,_=build()
    report={'issue':iso(ISSUE),'input_delay_days':9,'training_through':'2024-12-31'}
    for h in LEADS:
        m=np.asarray(history[h])
        i,block,g,t,x,d,y=m[:,:7].T
        fit=(g==0)&(d<day('2025-01-01'))
        support=Counter(map(int,i[d<=ISSUE-9]))
        model=Ridge(alpha=10).fit(m[fit,9:],y[fit])
        control=Ridge(alpha=10).fit(m[fit,9:-3],y[fit])
        published=read('aqua-trial')[str(h)]
        np.testing.assert_allclose(model.coef_,published['refit']['weights'])
        s=target(ISSUE,h)
        pairs=[]
        with zipfile.ZipFile(DATA/'AlgaDoc-measurements.zip')as obs,zipfile.ZipFile(DATA/'AlgaDoc-POWER.zip')as weather:
            for p in obs.namelist():
                if not p.startswith('aqua/'):continue
                key=p.split('/')[1]
                meta=read('lakes').get(key) or read('more-lakes').get(key)
                if not meta or key+'.npz' not in weather.NameToInfo:continue
                records=json.loads(obs.read(p))
                past=[r for r in records if ISSUE-30<=day(r[0])<=ISSUE-9]
                prev=current('aqua',ISSUE,{'tail':past})
                if not prev:continue
                future=[r for r in records if r[0]==iso(s+7) and eligibility('aqua',s+16,r)=='ok']
                if len(future)!=1:continue
                lat,lon=meta[:2]
                details,raw=station(io.BytesIO(weather.read(key+'.npz')))
                if max(abs(details['point'][0]-lon),abs(details['point'][1]-lat))>.002:continue
                row,clim=inputs(raw,day(details['start']),ISSUE,s,prev,lat)
                if not row:continue
                b=int((lat+90)//5)*100+int((lon+180)//5)
                pairs.append([int(key),b,int(held(lat,lon)),support[int(key)],future[0][3],prev[3],clim,*row])
        result=dict(target_start=iso(s),target_end=iso(s+7),pairs=len(pairs),passed=False)
        report[str(h)]=result
        if not pairs:continue
        a=np.asarray(pairs)
        ids,blocks,geo,n,y,prior,clim=a[:,:7].T
        assert not set(blocks[geo==1])&set(block[fit])
        assert len(set(ids))==len(a)
        predicted=np.clip(a[:,7:]@np.asarray(published['weights'])+published['intercept'],-2,45)
        weather=np.clip(control.predict(a[:,7:-3]),-2,45)
        passed=True
        for name,subset in [('test',geo==0),('geographic',geo==1)]:
            for k,eligible in [('all_',n>=0),('',n>=3)]:
                mask=subset&eligible
                if not mask.any():
                    passed=False
                    continue
                r=score(predicted[mask],weather[mask],prior[mask],clim[mask],y[mask],ids[mask],blocks[mask],0.)
                del r['coverage80']
                result[k+name]=r
                if k:continue
                if r['lakes']<15 or r['blocks']<8 or r['mae']>=min(r[z]for z in ('weather_mae','climate_mae','persistence_mae')):passed=False
                if name=='geographic' and r['gain_ci95'][0]<=0:passed=False
        result['passed']=passed
    (DATA/'AlgaDoc-aqua-season.json').write_text(json.dumps(report,indent=1,allow_nan=False))
    print(json.dumps(report))
if __name__=='__main__':
    if '--collect' in sys.argv:collect()
    else:check()
