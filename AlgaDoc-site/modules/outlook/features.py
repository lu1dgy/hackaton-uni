"""One causal feature builder for historical scoring and the AlgaDoc service."""
import numpy as np
from .archive import day, iso, EPOCH
from .sources import DAILY

START=day('2017-01-01')
HORIZONS=(14,30)
MIN_REF=60
MIN_SEASON=12
STATIC=['sin','cos','latitude','longitude','log_reference_days','reference_median','reference_p80','temp_ref','turbidity_ref','log_season_days','season_rate','season_chl_ratio','season_temp','season_turbidity','season_chl_sd','season_coverage','recent_years_rate','recent_season_rate','recent_season_ratio','recent_season_temp','recent_season_turbidity','log_recent_season_days']
THERMAL=['temperature','temp_age','temperature_anomaly']
DYNAMIC=['chl_ratio','turbidity','chl_sd','temperature_sd','turbidity_sd','coverage','7d_chl_ratio','30d_chl_ratio','30d_temp','30d_turbidity','30d_event_rate','30d_observations','chl_rate_per_day','turbidity_rate_per_day','temp_rate_per_day']
WX=[f'{name}_{period}' for period in ('week','previous3weeks') for name in ('t_air','pressure','speed','rain','sun','wind_from_e','wind_from_n','wind_power_proxy')]
NAMES=STATIC+THERMAL+DYNAMIC+WX
def phase(days):
    # Mean tropical year, avoids leap day discontinuities in the circular windows.
    return np.remainder(np.asarray(days)+1,365.2425)

def weather_array(d,issues):
    """ERA5 means over complete D−13…D−7 and D−34…D−14 calendar windows."""
    issues=np.atleast_1d(issues).astype(int)
    out=np.full((len(issues),len(WX)),np.nan)
    if not d or d.get('time') is None or not len(d['time']):return out
    days=np.array([day(x) for x in d['time']])
    if np.any(np.diff(days)<=0):raise ValueError('Duplicate or unsorted ERA5 dates')
    if any(d.get(k) is None or len(d[k])!=len(days) for k in DAILY):return out
    a=np.array([d[k] for k in DAILY],float).T
    theta=np.deg2rad(a[:,5])
    v=np.column_stack([a[:,:5],a[:,2]*np.sin(theta),a[:,2]*np.cos(theta),a[:,2]**3])
    # Match each UTC date. A missing date cannot be replaced by the next observation.
    for j,(oldest,newest) in enumerate([(13,7),(34,14)]):
        wanted=issues[:,None]-np.arange(oldest,newest-1,-1)
        idx=np.minimum(np.searchsorted(days,wanted),len(days)-1)
        good=(days[idx]==wanted).all(axis=1)
        out[good,8*j:8*j+8]=v[idx[good]].mean(axis=1)
    return out

def bounds(a,issues,lead):
    lo,hi=np.searchsorted(a[:,0],(issues+lead,issues+lead+7))
    cells=a[np.minimum(lo[:,None]+np.arange(7),len(a)-1),1]
    mask=(np.arange(7)<(hi-lo)[:,None])
    vals=np.sort(np.where(mask,cells,np.inf),axis=1)
    n=hi-lo
    k=np.arange(len(n))
    return (vals[k,np.maximum(n-1,0)//2]+vals[k,n//2])/2,n

def prefix(a,lo,hi):
    s=np.vstack((np.zeros((1,a.shape[1])),a.cumsum(axis=0)))
    return (s[hi]-s[lo])/np.maximum(hi-lo,1)[:,None]

def build(a,coords,issues,lead,wx=None):
    """Rows never see observations on or after the issue day. Empty eligibility is explicit."""
    issues=np.atleast_1d(issues).astype(int)
    ref=a[a[:,0]<START]
    if len(ref)<MIN_REF or np.ptp(ref[:,0])<730: return None
    p50,p80=np.percentile(ref[:,1],[50,80])
    if p80<=0 or p50>=p80: return None
    d=a[:,0]
    hit=(a[:,1]>p80).astype(float)
    phi=phase(issues+lead+3)
    # Index by integer bins so all rolling windows are circular and reproducible.
    idx=phase(d).astype(int)
    season=(np.abs((phi[:,None]-idx[None,:]+182.62125)%365.2425-182.62125)<=28)
    base=season[:,:len(ref)]
    count=base.sum(axis=1)
    r=base@np.column_stack([hit[:len(ref)],ref[:,1:5],ref[:,7]])/np.maximum(1,count)[:,None]
    prior=(r[:,0]*count+2)/(count+10)
    # Growing history, only completed observations ending at least 60 days before issue.
    cutoff=np.maximum(len(ref),np.searchsorted(d,issues-59))
    ii=np.arange(len(d))
    usable=season & (ii>=len(ref)) & (ii<cutoff[:,None])
    n=usable.sum(axis=1)
    recent=usable@np.column_stack([hit,a[:,1:4]])
    rich=(recent+r[:,:4]*15)/(n+15)[:,None]
    allrate=(np.r_[0,hit[len(ref):].cumsum()][cutoff-len(ref)]+4)/(cutoff-len(ref)+20)
    rad=phi*2*np.pi/365.2425
    const=np.tile([*coords[:2],np.log1p(len(ref)),p50,p80,np.median(ref[:,2]),np.median(ref[:,3])],(len(issues),1))
    static=np.column_stack([np.sin(rad),np.cos(rad),const,np.log1p(count),prior,r[:,1]/p80,r[:,2:],allrate,rich[:,0],rich[:,1]/p80,rich[:,2:],np.log1p(n)])
    # Last satellite day is D-2 at the latest. Forecast replay uses the defined latency, not today's data.
    end=np.searchsorted(d,issues-1)
    last=a[np.maximum(end-1,0)]
    age=issues-last[:,0]
    lo30=np.searchsorted(d,issues-30)
    lo7=np.searchsorted(d,issues-7)
    mean=prefix(np.column_stack([a[:,1:4],hit]),lo30,end)
    week=prefix(a[:,1:2],lo7,end)[:,0]
    week[lo7>=end]=np.nan
    prev=a[np.maximum(end-2,0)]
    delta=(last[:,1:4]-prev[:,1:4])/np.maximum(1,last[:,0]-prev[:,0])[:,None]
    delta[(end<2)|(prev[:,0]<issues-30)]=np.nan
    thermal=np.column_stack([last[:,2],age,last[:,2]-r[:,2]])
    dyn=np.column_stack([last[:,1]/p80,last[:,3:7],last[:,7],week/p80,mean[:,0]/p80,mean[:,1:],end-lo30,delta[:,[0,2,1]]])
    thermal[lo30>=end]=np.nan
    dyn[lo30>=end]=np.nan
    X=np.column_stack([static,thermal,dyn,weather_array(wx,issues)])
    assert X.shape[1]==len(NAMES)
    return X,count>=MIN_SEASON,float(p80),count
