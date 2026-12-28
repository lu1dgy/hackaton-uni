"""AlgaDoc GLCD250-MOD research inference. NumPy only, no I/O, no cross-product routing."""
from datetime import date
import numpy as np

PRODUCT='GLCD250-MOD'
GAP=727
YEAR=365.2425
NAMES=['rolling_logit','narrow_delta','wide_delta','log_level','log_sd','near_threshold',
       'weekly_delta','reference_support','recent_delta','level_delta','offseason_event','offseason_level']
def day(iso):return (date.fromisoformat(iso)-date(2000,1,1)).days
def phase(d):return (d+1)%YEAR
def circular(t,d,width):return np.abs((phase(t)[:,None]-phase(d)[None,:]+YEAR/2)%YEAR-YEAR/2)<=width
def rounded(p):return np.fromiter((round(float(v),5)for v in p),dtype=float,count=len(p))
def weekly(d,v,anchor):
    """Only complete seven-day spans with >=2 observed days are used downstream."""
    start=d-(d-anchor)%7
    s,ix,n=np.unique(start,return_index=True,return_counts=True)
    assert (n<=7).all()
    members=v[np.minimum(ix[:,None]+np.arange(7),len(v)-1)]
    sorted_values=np.sort(np.where(np.arange(7)<n[:,None],members,np.inf),axis=1)
    j=np.arange(len(n))
    med=(sorted_values[j,(n-1)//2]+sorted_values[j,n//2])/2
    use=(n>=2)&(s>=day('2002-01-01'))
    return s[use],med[use]
def reference_at(d,hit,level,u):
    # Chronological data are sorted on circular phase only for this range sum.
    j=np.argsort(phase(d),kind='stable')
    phi=phase(d[j])
    grid=np.r_[phi-YEAR,phi,phi+YEAR]
    data=np.tile(np.stack([hit[j],level[j]],axis=1),(3,1))
    acc=np.vstack([np.zeros(2),np.cumsum(data,axis=0)])
    lo=np.searchsorted(grid,phase(u)-28,'left')
    hi=np.searchsorted(grid,phase(u)+28,'right')
    cnt=hi-lo
    sums=acc[hi]-acc[lo]
    return (sums[:,0]+2)/(cnt+10),(sums[:,1]+10*level.mean())/(cnt+10)
def features(a,issues,h,*,product):
    """a is the service GLCD matrix [day number, lake mean, spatial SD]. No ID or coordinates."""
    if product!=PRODUCT or h not in (14,30):raise ValueError('Expected GLCD250-MOD and 14 or 30 days')
    t=np.atleast_1d(issues)
    if t.ndim!=1 or not len(t) or not np.issubdtype(t.dtype,np.integer):raise ValueError('Need integer issue days')
    t=t.astype(np.int64);c=t-GAP
    if c.min()<day('2016-12-31'):raise ValueError('Incomplete GLCD reference')
    if np.ptp(t%7):raise ValueError('Batch issues must share a weekday')
    a=np.asarray(a)
    if a.ndim!=2 or a.shape[1]!=3:raise ValueError('Expected three-column daily GLCD series')
    a=a[(a[:,0]>=day('2002-01-01'))&(a[:,0]<=c.max())].astype(float)
    if not np.isfinite(a).all() or np.any(a[:,1]<0) or np.any(a[:,0]%1!=0) or np.any(np.diff(a[:,0])<=0):
        raise ValueError('Invalid GLCD observations')
    d=a[:,0].astype(int);v=a[:,1];split=d.searchsorted(day('2017-01-01'))
    if split<60 or d[split-1]-d[0]<730:return None
    p50,p80=np.percentile(v[:split],[50,80])
    if p50>=p80 or p80<=0:return None
    hit=(v>p80).astype(float)
    x=np.log(np.clip(v/p80,np.exp(-2.),np.exp(2.)))
    z=np.column_stack([hit,x,x*x,np.abs(x)<=.10])
    old=d[:split];new=d[split:]
    centre=t+h+3
    known=new[None,:]<=c[:,None]
    mask=circular(centre,old,28)
    n=mask.sum(axis=1)
    before=(mask@z[:split])/np.maximum(n,1)[:,None]
    current=circular(centre,new,28)&known
    count=current.sum(axis=1)
    recent=(current@z[split:]+15*before)/(count+15)[:,None]
    r=recent[:,0]
    def difference(width):
        base=circular(centre,old,width)
        extra=circular(centre,new,width)&known
        k=base.sum(axis=1)
        rate=np.divide(base@hit[:split],k,out=before[:,0].copy(),where=k>0)
        return (extra@hit[split:]+15*rate)/(extra.sum(axis=1)+15)-r
    first,med=weekly(d,v,t[0]+h)
    weeks=circular(centre,first+3,28)&(first[None,:]+6<=c[:,None])
    delta=(weeks@(med>p80).astype(float)+15*r)/(weeks.sum(axis=1)+15)-r
    exp_hits,exp_x=reference_at(old,hit[:split],x[:split],new)
    outside=known&~current
    residual=(outside@np.column_stack([hit[split:]-exp_hits,x[split:]-exp_x]))/(outside.sum(axis=1)+30)[:,None]
    prob=np.clip(r,.01,.99)
    offset=np.log(prob)-np.log1p(-prob)
    X=np.column_stack([offset,difference(14),difference(56),recent[:,1],
        np.sqrt(np.maximum(recent[:,2]-recent[:,1]**2,0)),recent[:,3],delta,np.log1p(n),
        r-before[:,0],recent[:,1]-before[:,1],residual])
    assert X.shape==(len(t),len(NAMES)) and np.isfinite(X).all()
    last=d[d.searchsorted(c,side='right')-1]
    assert (last<=c).all()
    return dict(X=X,ok=n>=12,p80=float(p80),rolling=rounded(r),last=last,nref=n,npost=count)
def proba(model,X,issues,h):
    t=np.atleast_1d(issues)
    if model.get('product')!=PRODUCT or model.get('lead')!=h or model.get('lag')!=GAP:
        raise ValueError('Wrong artifact for GLCD')
    if t.min()-GAP<day(model['train_through']):raise ValueError('Artifact depends on future labels')
    size=len(model['features'])
    if model['features']!=NAMES[:size] or size not in (1,8,12):raise ValueError('Feature schema')
    x=np.asarray(X,dtype=float)
    if x.shape!=(len(t),len(NAMES)):raise ValueError('Wrong rows')
    z=np.clip((x[:,:size]-model['center'])/model['scale'],-4,4)
    logits=x[:,0]+model['intercept']+z@np.asarray(model['weights'])
    return rounded(1/(1+np.exp(-logits)))
def predict(artifact,history,when,h,*,product):
    """Return a detached experimental result. Does not alter the service output or its admission criteria."""
    if artifact.get('schema')!='AlgaDoc-glcd-727-v1' or product!=PRODUCT or h not in (14,30):
        raise ValueError('Wrong GLCD artifact, product or lead')
    if not isinstance(when,(int,np.integer)):raise ValueError('Use an integer day from the archive')
    model=artifact['models'][str(h)]
    if when-GAP<day(model['train_through']):raise ValueError('Training labels not yet available')
    result=features(history,[when],h,product=product)
    if not result or not result['ok'][0]:return None
    val=proba(model,result['X'],[when],h)
    return dict(product=PRODUCT,lead=h,probability=float(val[0]),rolling=float(result['rolling'][0]),
                p80=result['p80'],cutoff=int(when-GAP),last_used=int(result['last'][0]),experimental=True)
