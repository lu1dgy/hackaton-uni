"""Within-product GLCD250-MOD features. No mixing of incompatible chlorophyll scales."""
import numpy as np
from .archive import day,iso
from .features import phase,prefix
SEASON=['sin','cos','latitude','longitude','ref_p50','ref_p80','log_reference','season_n','season_p','season_ratio','season_sd',
        'recent_season_n','recent_season_p','recent_season_ratio','recent_rate']
RECENT=['last_ratio','optical_age','last_spatial_sd','ratio_previous_30d','hits_previous_30d','n_last_30d','change_per_day']
POWER=[k+'_'+suffix for suffix in ('week','previous21') for k in ('air','rain','humidity','wind','wind_from_e','wind_from_n','wind_cubed','surface_pressure')]+['air_difference','pressure_difference','rain_difference','wind_difference']
NAMES=SEASON+RECENT+POWER

def meteorology(origin,daily,issue):
    # Latest day D-5. Wind speed cubed is context, not a current measurement.
    result=np.full((len(issue),len(POWER)),np.nan)
    if daily is None or not len(daily):return result
    v=np.array(daily,float)
    theta=np.deg2rad(v[:,4])
    weather=np.column_stack([v[:,:4],v[:,3]*np.sin(theta),v[:,3]*np.cos(theta),v[:,3]**3,v[:,5]])
    for j,delays in enumerate([np.arange(5,12),np.arange(12,33)]):
        k=np.asarray(issue,dtype=int)[:,None]-origin-delays
        good=(k[:,-1]>=0)&(k[:,0]<len(v))
        result[good,j*8:j*8+8]=weather[k[good]].mean(axis=1)
    result[:,-4:]=result[:,[0,7,1,3]]-result[:,[8,15,9,11]]
    return result

def build(a,coords,issues,lead,power=None):
    """a = [day, mean, spatial SD]. Labels are computed separately from future rows."""
    issues=np.atleast_1d(issues).astype(int)
    start=day('2017-01-01')
    a=a[a[:,0]>=day('2002-01-01')]
    ref=a[a[:,0]<start]
    if len(ref)<60 or np.ptp(ref[:,0])<730 or np.min(issues)<start:return
    p50,p80=np.percentile(ref[:,1],[50,80])
    if p50>=p80 or p80<=0:return
    d=a[:,0];hit=(a[:,1]>p80).astype(float)
    theta=phase(issues+lead+3)
    season=np.abs((theta[:,None]-phase(d)[None,:]+182.62125)%365.2425-182.62125)<=28
    mask=season[:,:len(ref)]
    count=mask.sum(axis=1)
    prior=mask@np.column_stack([hit[:len(ref)],ref[:,1]/p80,ref[:,2]])/np.maximum(1,count[:,None])
    prob=(prior[:,0]*count+2)/(count+10)
    recent=season&(d>=start)&(d[None,:]<=issues[:,None]-60)
    n=recent.sum(axis=1)
    r=(recent@np.column_stack([hit,a[:,1]/p80])+prior[:,:2]*15)/(n[:,None]+15)
    hi=np.maximum(len(ref),np.searchsorted(d,issues-59))-len(ref)
    rr=(np.r_[0,hit[len(ref):].cumsum()][hi]+4)/(hi+20)
    const=np.tile([*coords[:2],p50,p80,np.log1p(len(ref))],(len(issues),1))
    rad=theta*2*np.pi/365.2425
    baseline=np.column_stack([np.sin(rad),np.cos(rad),const,count,prob,prior[:,1:],n,r,rr])
    end=np.searchsorted(d,issues-2)
    lo=np.searchsorted(d,issues-30)
    last=a[np.maximum(0,end-1)]
    prev=a[np.maximum(0,end-2)]
    mean=prefix(np.column_stack([a[:,1]/p80,hit]),lo,end)
    change=(last[:,1]-prev[:,1])/np.maximum(1,last[:,0]-prev[:,0])
    change[end-lo<2]=np.nan
    optical=np.column_stack([last[:,1]/p80,issues-last[:,0],last[:,2],mean,end-lo,change])
    optical[end<=lo]=np.nan
    wx=meteorology(*power,issues) if power is not None else np.full((len(issues),len(POWER)),np.nan)
    X=np.column_stack([baseline,optical,wx])
    assert X.shape[1]==len(NAMES)
    return X,count>=12,float(p80),count
