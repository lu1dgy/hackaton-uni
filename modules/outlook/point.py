"""Conditional weekly NDCI at fixed 100 m stations. Independent of lake-wide Chl-a models."""
from collections import defaultdict
from pathlib import Path
import csv,json,datetime as dt
import numpy as np
from .archive import DATA,iso,day
from .features import HORIZONS,phase
from .spatial import utc

ROOT=DATA.parents[1]/'water/history'
def read_rows(path):
    with path.open(encoding='utf-8-sig') as f:
        rows=list(csv.DictReader(f))
    if not rows:return [],None
    station={k:rows[0][k] for k in ['site_id','lat','lon','reservoir_id']}
    by_day=defaultdict(list)
    for r in rows:
        if any(r[k]!=v for k,v in station.items()):raise ValueError('Mixed station identifiers')
        if int(r['valid_pixels'])>=15 and float(r['area_m2'])==10000:
            x=float(r['ndci'])
            if np.isfinite(x) and -1<=x<=1:by_day[day(r['observed_at'][:10])].append(x)
    return np.array([(d,np.median(by_day[d])) for d in sorted(by_day)]),station

def inputs(a,t,h):
    history=a[a[:,0]<=t-2]
    if len(history)<90 or t-history[-1,0]>21:return
    rng=(phase(history[:,0])-phase(t+h+3)+182.62125)%365.2425-182.62125
    comp=history[(np.abs(rng)<=30)&(history[:,0]<t-180)]
    if len(comp)<10:return
    recent=history[history[:,0]>=t-45]
    base=float(np.median(comp[:,1]))
    phi=float(phase(t+h+3)*2*np.pi/365.2425)
    vals=recent[:,1]
    return np.array([base,np.sin(phi),np.cos(phi),np.sin(2*phi),np.cos(2*phi),vals[-1],np.median(vals),np.std(vals),
                 (vals[-1]-vals[0])/max(1,recent[-1,0]-recent[0,0]),t-recent[-1,0],len(vals)])
def train(a,station,date):
    result={'site':station,'days':len(a),'last':iso(a[-1,0]),'last_ndci':float(a[-1,1]),'issued':date,'weekly':[]}
    for h in HORIZONS:
        rows=[]
        for t in range(day('2019-01-06'),day(date)-h-6,7):
            if t<day('2024-01-01')<=t+h+6:continue
            x=inputs(a,t,h)
            future=a[(a[:,0]>=t+h)&(a[:,0]<t+h+7),1]
            if x is not None and len(future):rows.append([t,np.median(future),*x])
        if not rows: continue
        m=np.array(rows)
        fit=m[:,0]<day('2024-01-01')
        if fit.sum()<80 or (~fit).sum()<40:continue
        x=m[:,2:]
        center=x[fit].mean(axis=0)
        scale=np.maximum(1e-7,x[fit].std(axis=0))
        y=m[:,1]
        intercept=y[fit].mean()
        xf=(x[fit]-center)/scale
        ## Pre-specified ridge penalty. No tuning on held-out dates.
        coeff=np.linalg.solve(xf.T@xf+50*np.eye(xf.shape[1]),xf.T@(y[fit]-intercept))
        def pred(x):return (x-center)/scale@coeff+intercept
        testerr=y[~fit]-pred(x[~fit])
        current=inputs(a,day(date),h)
        item=dict(lead=h,n_train=int(fit.sum()),n_test=int((~fit).sum()),mae=float(abs(testerr).mean()),
            baseline_mae=float(np.abs(y[~fit]-x[~fit,0]).mean()),p10_p90_residual=np.percentile(testerr,[10,90]).tolist(),
            intercept=float(intercept),coeff=coeff.tolist(),center=center.tolist(),scale=scale.tolist())
        if current is not None:
            item.update(ndci=float(pred(current)),baseline=float(current[0]))
        result['weekly'].append(item)
    return result

def run():
    output={}
    for p in sorted(ROOT.glob('*/AlgaDoc-water.csv')):
        a,station=read_rows(p)
        if len(a)<170:continue
        result=train(a,station,utc().isoformat())
        if result['weekly']:
            output[station['site_id']]=result
            print(station['site_id'],result['days'],[{k:v for k,v in x.items() if k not in ('coeff','scale','center')}for x in result['weekly']])
    (DATA/'AlgaDoc-point.json').write_text(json.dumps(output,indent=1,allow_nan=False))
if __name__=='__main__':run()
