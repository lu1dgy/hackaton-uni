"""AlgaDoc research only. Local seasonal odds adjustment, no fitted parameters."""
from datetime import date
import numpy as np

GAP=1458
YEAR=365.2425
def _day(y):return (date(y,1,1)-date(2000,1,1)).days
def _phase(a):return (a+1)%YEAR
def _logit(p):return np.log(p)-np.log1p(-p)
def _round(p):return np.fromiter((round(float(x),5) for x in p),float,len(p))

def batch(history,issues,h,*,product,limits=None):
    """Lakes_cci archive.load layout, integer days since 2000-01-01. limits is for the predeclared sensitivity only."""
    if product!='Lakes_cci' or h not in (14,30):raise ValueError('AlgaDoc needs Lakes_cci and lead 14 or 30')
    t=np.atleast_1d(issues)
    if t.ndim!=1 or not len(t) or not np.issubdtype(t.dtype,np.integer):raise ValueError('Integer issue dates expected')
    t=t.astype(np.int64)
    c=t-GAP if limits is None else np.asarray(limits,dtype=np.int64)
    if c.shape!=t.shape or np.any(c>t-1095) or np.any(c<_day(2017)-1):raise ValueError('Incomplete reference or wrong gap')
    a=np.asarray(history)
    if a.ndim!=2 or a.shape[1]<2:raise ValueError('Expected daily lake means')
    a=a[(a[:,0]>=_day(2002))&(a[:,0]<=max(c)),:2].astype(float)
    if not np.isfinite(a).all() or np.any(np.diff(a[:,0])<=0) or np.any(a[:,0]%1!=0):raise ValueError('Invalid lake chronology')
    d=a[:,0].astype(np.int64)
    ref=d<_day(2017)
    if ref.sum()<60 or np.ptp(d[ref])<730:return None
    p50,p80=np.percentile(a[ref,1],[50,80])
    if p80<=0 or p50>=p80:return None
    y=(a[:,1]>p80).astype(float)
    phi=_phase(d).astype(int)
    centre=_phase(t+h+3)
    # All rows through 2015 form the local, smoothed seasonal reference.
    old=d<_day(2016)
    def smoothing(mask,centres):
        bins=np.bincount(phi[mask],minlength=366)
        hits=np.bincount(phi[mask],weights=y[mask],minlength=366)
        j=np.arange(366)
        match=np.abs((centres[:,None]-j+YEAR/2)%YEAR-YEAR/2)<=28
        count=match@bins
        yes=match@hits
        return count,yes,(yes+2)/(count+10)
    nref,href,_=smoothing(ref,centre)
    ok=nref>=12
    nd=d[~old]
    ny=y[~old]
    _,_,base=smoothing(old,np.r_[centre,_phase(nd)])
    q,expected=base[:len(t)],base[len(t):]
    season=np.abs((centre[:,None]-phi[None,~old]+YEAR/2)%YEAR-YEAR/2)<=28
    allowed=nd[None,:]<=c[:,None]
    # Each forecast only uses days at or before its own cutoff.
    w=np.where(allowed,np.exp2((nd[None,:]-c[:,None])/GAP),0.)
    out=w*(~season)
    W=out.sum(axis=1)
    e=np.divide(out@expected,W,out=np.full(len(t),.20),where=W>0)
    r=(out@ny+15*e)/(W+15)
    shift=np.where(W>0,_logit(r)-_logit(e),0.)
    prior=1/(1+np.exp(-(_logit(q)+shift)))
    local=w*season
    support=local.sum(axis=1)
    p=(local@ny+15*prior)/(support+15)
    # The incumbent has 2016 in its reference. The candidate has 2016 in its newer signal.
    recent=season&allowed&(nd>=_day(2017))
    rolling=(recent@ny+15*(href/np.maximum(1,nref)))/(recent.sum(axis=1)+15)
    last=d[d.searchsorted(c,side='right')-1]
    return dict(ok=ok,p80=np.full(len(t),p80),nref=nref,probability=np.where(ok,_round(p),np.nan),
                rolling=np.where(ok,_round(rolling),np.nan),age=t-last,season_weight=support,
                outside_weight=W,season_days=(season&allowed).sum(axis=1),odds_shift=shift)

def estimate(history,when,h,*,product):
    """One research forecast. Never write to production, never substitute another product."""
    if not isinstance(when,(int,np.integer)):raise ValueError('Need a day number')
    if product!='Lakes_cci' or h not in (14,30):raise ValueError('Unsupported series or horizon')
    if when-GAP<_day(2017)-1:return None
    result=batch(history,[when],h,product=product)
    if result is None or not result['ok'][0]:return None
    return {key:value[0].item()for key,value in result.items()}
