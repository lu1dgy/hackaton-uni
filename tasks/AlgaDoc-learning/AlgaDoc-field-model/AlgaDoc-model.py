"""AlgaDoc local daily forecasts. Inputs: sorted (sample day, concentration) and Secchi (day, metres)."""
import numpy as np

FEATURES=['log_median','season_log_ratio','last_log_ratio','last_decay','last_three_log_ratio',
          'log_age','log_n','sin','cos','disk_log_median','disk_last_decay','disk_season_log_ratio']
ARMS={'history':9,'secchi':12}
def mask_median(v,m):
    n=m.sum(axis=1)
    y=np.full(len(n),np.nan)
    if len(v):
        ok=np.flatnonzero(n)
        a=np.sort(np.where(m,v,np.inf),axis=1)
        y[ok]=(a[ok,(n[ok]-1)//2]+a[ok,n[ok]//2])/2
    return y
def seasonal(target,d):
    gap=target[:,None]-d[None,:]
    return (gap>180)&(np.abs((gap+182.62125)%365.2425-182.62125)<=60)
def features(water,disk,issues,h,lag=14):
    """Compute on all requested issues. No sample-schedule or outcome argument."""
    issues=np.atleast_1d(issues).astype(int)
    if lag not in (14,30)or h not in (14,30):raise ValueError('Unsupported delay or horizon')
    if not len(issues):return None
    w=water[water[:,0]<=issues.max()-lag,:2]
    s=disk[disk[:,0]<=issues.max()-lag,:2]
    for rows in (w,s):
        if not np.isfinite(rows).all()or np.any(rows[:,1]<=0)or np.any(rows[:,0]%1)or np.any(np.diff(rows[:,0])<=0):
            raise ValueError('Input must be positive and aggregated once by date')
    if len(w)<3:return None
    d=w[:,0].astype(int);v=w[:,1]
    n=d.searchsorted(issues-lag,side='right')
    eligible=(n>=3)&(d[np.maximum(n-1,0)]-d[0]>=60)&seasonal(issues+h,d).any(axis=1)
    if not eligible.any():return None
    t=issues[eligible];n=n[eligible]
    recent=d[n-1];age=t-recent
    past=d[None,:]<=t[:,None]-lag
    matching=seasonal(t+h,d)&past
    median=mask_median(v,past)
    season=mask_median(v,matching)
    last=v[n-1]
    short=np.log(v[(n-1)[:,None]-np.arange(3)]).mean(axis=1)
    theta=((t+h+1)%365.2425)*2*np.pi/365.2425
    r=np.log(last/median)
    ex=np.full((len(t),3),np.nan)
    diskday=np.full(len(t),-1,dtype=int)
    if len(s):
        sd=s[:,0].astype(int);sv=s[:,1];sn=sd.searchsorted(t-lag,side='right')
        k=np.maximum(0,sn-1)
        use=(sn>0)&(t-sd[k]<=365)
        if use.any():
            diskday[use]=sd[k[use]]
            permitted=sd[None,:]<=t[use,None]-lag
            base=mask_median(sv,permitted)
            hist=mask_median(sv,permitted&seasonal(t[use]+h,sd))
            ex[use,0]=np.log(base)
            ex[use,1]=np.log(sv[k[use]]/base)*np.exp(-(t[use]-sd[k[use]])/60)
            ex[use,2]=np.log(hist/base)
    X=np.column_stack([np.log(median),np.log(season/median),r,r*np.exp(-age/60),short-np.log(median),
                       np.log1p(age),np.log1p(n),np.sin(theta),np.cos(theta),ex])
    assert np.all(np.isfinite(X[:,:9])) and np.all(age>=lag) and np.all(diskday<=t-lag)
    return dict(issue=t,median=median,seasonal=season,last=last,latest=recent,diskday=diskday,
                n=n,n_season=matching.sum(axis=1),X=X)
def transform(x,centre,scale):
    z=np.clip((x-centre)/scale,-3,3)
    return np.where(np.isfinite(z),z,0.)
def estimate(model,features):
    names=model['features']
    if names!=FEATURES[:ARMS[model['arm']]]:raise ValueError('Wrong feature schema')
    v=features['X'][:,:len(names)]
    z=transform(v,model['center'],model['scale'])
    return features['median']*np.exp(model['intercept']+z@np.asarray(model['weights']))
