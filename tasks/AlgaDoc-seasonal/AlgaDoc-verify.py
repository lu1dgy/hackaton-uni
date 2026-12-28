"""Rebuild labels, times, leakage checks and published metric denominators without model fitting."""
import hashlib
import io
import json
from pathlib import Path
import runpy
import zipfile
import numpy as np
from scipy.stats import rankdata

HERE=Path(__file__).resolve().parent
M=runpy.run_path(str(HERE/'AlgaDoc-fit.py'))
from modules.outlook.features import build,NAMES
from modules.outlook.archive import day,DATA,iso
from modules.outlook.forecast import read
from modules.outlook.prepare import held
from modules.outlook.power import station
from modules.outlook.anomalies import contrasts


def expect(value,msg):
    if not value:raise ValueError(msg)


def verify(h,spec):
    a=np.load(M['WORK']/f'AlgaDoc-{h}.npy',allow_pickle=False)
    idx=np.r_[0,np.flatnonzero(np.diff(a[:,0]))+1,len(a)]
    lakes=read('lakes')
    checks=0
    boot=0
    wx=0
    with zipfile.ZipFile(DATA/'AlgaDoc-water.zip')as z,zipfile.ZipFile(M['pinned_power']())as weather:
        for j,k in zip(idx[:-1],idx[1:]):
            b=a[j:k]
            i=str(int(b[0,0]))
            coords=lakes[i]
            raw=np.frombuffer(z.read(i),dtype='<i4').reshape(10,-1).T.astype(float)/10
            d=raw[:,0].astype(int)
            t=b[:,3].astype(int)
            expect(np.all(np.diff(t)>0) and np.all(np.diff(d)>0),'dates')
            expect(np.all((t-day('2021-01-03'))%7==0),'origin')
            expect(np.all((b[:,2]==3)==held(*coords[:2])),'held')
            expect(np.all((b[:,2]<2)==(t+h+6<day('2022-01-01'))),'split')
            expect(np.all((b[:,2]>=2)==(t>=day('2022-01-01'))),'overlap')
            expect(np.all(t+h+6<day('2023-01-01')),'end')
            lo=np.searchsorted(d,t+h)
            hi=np.searchsorted(d,t+h+6,side='right')
            count=hi-lo
            expect(np.array_equal(count,b[:,4]) and np.all(count>=1),'days')
            p80=np.percentile(raw[d<=day('2016-12-31'),1],80)
            week=np.full((len(t),7),np.nan)
            for col in range(7):
                rows=count>col
                week[rows,col]=raw[lo[rows]+col,1]
            expect(np.array_equal(np.nanmedian(week,axis=1)>p80,b[:,5]),'targets')
            take=np.searchsorted(d,t-1458,side='right')
            expect(np.array_equal(b[:,7],d[take-1]),'cutoff')
            # One independent production replay per lake and lead plus additional boundary cases.
            selection={int(i)%len(t),0,len(t)-1}
            for n in sorted(selection):
                x=raw[:take[n]]
                f,ok,threshold,_=build(x,coords,[t[n]],h)
                expect(ok[0] and threshold==p80 and abs(f[0,NAMES.index('recent_season_rate')]-b[n,6])<1e-10,'production baseline')
                keep,threshold,rolling,features,last=M['features'](x,[t[n]],h)
                expect(keep[0] and threshold==p80 and abs(rolling[0]-b[n,6])<1e-10 and last[0]==b[n,7],'truncated history')
                expect(np.allclose(features[0],b[n,8:20],atol=1e-10,rtol=0),'causality')
                boot+=1
            if f'{i}.npz' in weather.NameToInfo:
                meta,data=station(io.BytesIO(weather.read(i+'.npz')))
                pos=day(meta['start'])
                n=int(i)%len(t)
                values=contrasts(data[:t[n]-4-pos],pos,[t[n]])[0].round(5)
                expect(np.allclose(b[n,20:],values,equal_nan=True,atol=0,rtol=0),'weather causality')
                wx+=1
            checks+=len(t)
    expect(checks==len(a),'missing rows')
    for variant in ('core','with_weather'):
        weights=np.array(spec[variant]['coefficients'])
        data=a[:,:8+len(weights)]
        good=np.isfinite(data).all(axis=1)
        for label,summary in spec[variant]['checks'].items():
            group={'time':2,'geography':3,'development':1}[label.split('_')[0]]
            mask=good&(a[:,2]==group)&(a[:,4]>=(1 if label.endswith('one_or_more')else 2))
            if label.endswith('season'):
                gap=np.abs((a[:,3]-day('2026-12-28'))/365.2425)
                mask&=np.abs(gap-np.rint(gap))*365.2425<=28
            v=data[mask]
            expect(len(v)==summary['rows'] and len(set(v[:,0]))==summary['lakes'],'support')
            y=v[:,5]
            odds=np.clip(v[:,6],.01,.99)
            odds=odds/(1-odds)*np.exp(np.sum(v[:,8:]*weights,axis=1))
            for model,p in [('baseline',v[:,6]),('candidate',odds/(1+odds))]:
                m=y.sum()
                auc=((rankdata(p)*y).sum()-m*(m+1)/2)/(m*(len(y)-m))
                expect(abs(auc-summary[model]['auc'])<1e-10,'AUC')
                expect(abs(np.mean((p-y)**2)-summary[model]['brier'])<1e-11,'Brier')
    return dict(rows=checks,water_truncation_checks=boot,weather_truncation_checks=wx)


if __name__=='__main__':
    results=json.loads((HERE/'AlgaDoc-scores.json').read_text())
    for name,value in results['checksums'].items():
        path=(HERE if name.endswith(('.py','.md'))else DATA)/name
        if name=='AlgaDoc-POWER.zip':path=M['pinned_power']()
        expect(hashlib.sha256(path.read_bytes()).hexdigest()==value,'source changed '+name)
    for h in (14,30):
        print(h,verify(h,results['lead'][str(h)]))
