"""Phase-matched forecast audit with a four-year observation gap. No online fitting."""
import io,zipfile,json,math
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from sklearn.linear_model import Ridge
from .features import NAMES,START,phase,bounds
from .archive import load,day,iso,CACHE,DATA
from .power import station
from .forecast import read,archive,utc
from .anomalies import contrasts
from .water_weather import regressors,amount
GAP=1458

def sample():
    matrix=np.load(CACHE/'matrix.npy',mmap_mode='r')
    lakes=read('lakes')
    parts=[]
    with zipfile.ZipFile(DATA/'AlgaDoc-POWER.zip') as weather:
        for a in np.split(matrix,np.flatnonzero(np.diff(matrix[:,0]))+1):
            i=str(int(a[0,0]))
            if i+'.npz' not in weather.NameToInfo:continue
            info,raw=station(io.BytesIO(weather.read(i+'.npz')))
            pos=lakes[i][:2]
            assert abs(pos[0]-info['point'][1])<.002 and abs(pos[1]-info['point'][0])<.002
            block=int((pos[0]+90)//5)*100+int((pos[1]+180)//5)
            history=load(archive(),i)
            t=a[:,1].astype(int)
            h=a[:,2].astype(int)
            y,n=bounds(history[:,[0,2]],t,h)
            assert np.array_equal(n,a[:,4])
            f={k:v.astype(float)for k,v in zip(NAMES,a[:,6:].T)}
            # Fixed pre-2017 history plus the portion of the newer record that
            # would have arrived under a 1458-day delay. No shifting of labels.
            ref=history[history[:,0]<START]
            p80=np.percentile(ref[:,1],80)
            assert np.allclose(f['reference_p80'],p80)
            more=history[(history[:,0]>=START)&(history[:,0]<=max(t)-GAP)]
            phi=phase(t+h+3)
            dates=phase(more[:,0]).astype(int)
            ok=(np.abs((phi[:,None]-dates[None,:]+182.62125)%365.2425-182.62125)<=28)&(more[None,:,0]<=t[:,None]-GAP)
            n=ok.sum(axis=1)
            rate=(f['season_rate']*(np.rint(np.expm1(f['log_season_days']))+10)-2)/np.rint(np.expm1(f['log_season_days']))
            rate=np.clip((15*rate+ok@(more[:,1]>p80).astype(float))/(15+n),0,1)
            temp=(15*f['season_temp']+ok@more[:,2])/(15+n)
            f['recent_season_temp']=temp
            wx=contrasts(raw,day(info['start']),t)
            old,_=regressors(f,wx,'temperature')
            previous=np.zeros(len(a))
            for lead in (14,30):
                w=read('water-weather')['temperature'+str(lead)]['weights']
                ix=h==lead
                previous[ix]=amount('temperature',temp[ix],old[ix]@w)
            rows=np.column_stack([a[:,:6],np.full(len(a),block),y,rate,temp,previous,f['temp_ref'],wx])
            good=np.isfinite(rows).all(axis=1)
            if good.any():parts.append(rows[good])
    return np.concatenate(parts)

def check(a,h,temp):
    b=a[a[:,2]==h]
    i,t,lead,g,n,bloom,blocks,measured,rate,base,old,central=b[:,:12].T
    x=b[:,12:]
    features=np.hstack([x,x*np.clip((base[:,None]-15)/12,-2,2),x*np.clip((base-central)[:,None]/12,-2,2)])
    train=(g==0)&(t+h+6<day('2020-01-01'))
    dev=(g==0)&(t>=day('2020-01-01'))&(t+h+6<day('2021-01-01'))
    test=(g==0)&(t>=day('2021-01-01'))
    geo=(g==1)&(t>=day('2021-01-01'))
    assert not set(blocks[train]) & set(blocks[geo])
    now=day(str(utc()))
    relevant=np.abs((phase(t)-phase(now)+182.62125)%365.2425-182.62125)<=28
    if temp:
        y=measured
        coef=Ridge(alpha=250,fit_intercept=False).fit(features[train],(y-base)[train]).coef_
        p=np.clip(base+features@coef,-2,45)
        err=lambda v:np.abs(v-y)
    else:
        y=bloom
        base=rate
        logits=np.log(np.clip(base,.01,.99)/np.clip(1-base,.01,.99))
        z=features[train]
        def objective(w):
            pred=logits[train]+z@w
            return np.sum(np.logaddexp(0,pred)-y[train]*pred)+250*w@w,z.T@(expit(pred)-y[train])+500*w
        res=minimize(objective,np.zeros(features.shape[1]),jac=True,method='L-BFGS-B')
        assert res.success
        coef=res.x
        p=expit(logits+features@coef)
        err=lambda v:(v-y)**2
    q=float(np.quantile(err(p)[dev],.80,method='higher'))
    out=dict(train=int(train.sum()),train_lakes=len(set(i[train])),weights=coef.tolist(),q80=q if temp else None,
             error='MAE °C' if temp else 'Brier',gap=GAP)
    def report(mask):
        loss=err(p)[mask]
        gain=err(base)[mask]-loss
        ids,idx=np.unique(i[mask],return_inverse=True)
        lakes=np.bincount(idx,weights=gain)/np.bincount(idx)
        tiles,j=np.unique(blocks[mask][np.unique(i[mask],return_index=True)[1]],return_inverse=True)
        val=np.bincount(j,weights=lakes)/np.bincount(j)
        boot=np.random.default_rng(99).choice(val,(2000,len(tiles))).mean(axis=1)
        return dict(n=int(mask.sum()),lakes=len(ids),blocks=len(tiles),error=float(loss.mean()),
                    seasonal=float(err(base)[mask].mean()),prior_weather=float(err(old)[mask].mean()) if temp else None,
                    coverage80=float((loss<=q).mean()) if temp else None,
                    gain_ci95=np.percentile(boot,[2.5,97.5]).tolist())
    for name,mask in [('development',dev),('test',test),('geographic',geo),('season_test',test&relevant),('season_geographic',geo&relevant)]:
        out[name]=report(mask)
    keys=['development','test','geographic','season_test','season_geographic']
    out['qualified']=all(out[k]['lakes']>=15 and out[k]['error']<out[k]['seasonal'] for k in keys) and out['geographic']['gain_ci95'][0]>0
    if temp:
        out['prior_weather_ok']=all(out[k]['lakes']>=15 and out[k]['prior_weather']<out[k]['seasonal']for k in keys)
        out['qualified']=out['qualified'] and (not out['prior_weather_ok'] or all(out[k]['error']<out[k]['prior_weather']for k in keys))
    return out
def run():
    a=sample()
    result={'issued':str(utc())}
    for h in (14,30):
        for temp,label in [(True,'temperature'),(False,'chlorophyll')]:
            record=check(a,h,temp)
            key=label+str(h)
            result[key]=record
            print(key,record['qualified'],[(k,round(v['error'],6),round(v['seasonal'],6),round(v['prior_weather'] or 0,6))for k,v in record.items()if isinstance(v,dict)],record['geographic']['gain_ci95'])
    (DATA/'AlgaDoc-season-check.json').write_text(json.dumps(result,indent=1,allow_nan=False))
if __name__=='__main__':run()
