"""AlgaDoc paired spatial bootstrap. Reuses the audited, outcome-neutral metric functions."""
import numpy as np
from sklearn.metrics import roc_auc_score
from functools import lru_cache
B=2000
SEED=28122026
def div(v,n):return float(v/n) if n else None
def mean(v):return float(np.mean(v)) if len(v) else None
def auc(y,p):return float(roc_auc_score(y,p)) if 0<y.sum()<len(y) else None
def subtract(x,y):return x-y if x is not None and y is not None else None
def per_lake_auc(ids,y,p):
    if not len(y):return 0,None
    _,j=np.unique(ids,return_inverse=True)
    val=np.rint(p*100000).astype('i8')
    group,ix,c=np.unique(j.astype('i8')*100001+val,return_inverse=True,return_counts=True)
    i=group//100001
    pos=np.bincount(ix,weights=y)
    neg=c-pos
    prior=np.r_[0,np.cumsum(np.bincount(i,weights=neg))[:-1]]
    num=np.bincount(i,weights=pos*(np.cumsum(neg)-prior[i]-.5*neg))
    den=np.bincount(i,weights=pos)*np.bincount(i,weights=neg)
    good=den>0
    return int(good.sum()),mean(num[good]/den[good])
@lru_cache(8)
def draws(m):
    return np.random.default_rng(SEED).multinomial(m,np.full(m,1/m),size=B).astype(float)
def pair_matrix(y,p,j,m):
    # Exact ties. Matrix rows are positive tiles and columns are negative tiles.
    ix=np.flatnonzero(y==1);ix=ix[np.argsort(p[ix])]
    loc=j[ix];scores=p[ix]
    K=np.zeros((m,m))
    neg=y==0
    for k in np.unique(j[neg]):
        values=np.sort(p[neg&(j==k)])
        wins=(np.searchsorted(values,scores,'left')+np.searchsorted(values,scores,'right'))*.5
        K[:,k]=np.bincount(loc,weights=wins,minlength=m)
    return K
def interval(v):
    if v is None or len(v)<.95*B:return [None,None]
    return np.percentile(v,[2.5,97.5]).tolist()
def errors(y,p0,p1,ids,tiles,boot):
    err0=(p0-y)**2;err1=(p1-y)**2
    gain=err0-err1
    auc0,auc1=auc(y,p0),auc(y,p1)
    n,a0=per_lake_auc(ids,y,p0);n1,a1=per_lake_auc(ids,y,p1)
    assert n==n1
    _,idx,j=np.unique(ids,return_index=True,return_inverse=True)
    lake_mean=np.bincount(j,weights=gain)/np.bincount(j) if len(j)else np.array([])
    block,u=np.unique(tiles,return_inverse=True)
    m=len(block)
    assert not len(tiles) or np.array_equal(tiles[idx][j],tiles)
    tile_mean=np.bincount(u[idx],weights=lake_mean)/np.bincount(u[idx]) if m else np.array([])
    out=dict(rolling_p=mean(p0),candidate_p=mean(p1),rolling_brier=mean(err0),candidate_brier=mean(err1),
             gain_brier=mean(gain),rolling_auc=auc0,candidate_auc=auc1,gain_auc=subtract(auc1,auc0),
             equal_lake_gain=mean(lake_mean),equal_tile_gain=mean(tile_mean),
             lakes_improved=int((lake_mean>0).sum()),blocks_improved=int((tile_mean>0).sum()),
             both_class_ids=n,within_rolling_auc=a0,within_candidate_auc=a1)
    replicates={k:None for k in ('gain_brier','gain_auc','equal_tile_gain','rolling_brier','candidate_brier','rolling_auc','candidate_auc')}
    if boot and m>=10:
        W=draws(m)
        amount=W@np.bincount(u)
        replicates['rolling_brier']=(W@np.bincount(u,weights=err0))/amount
        replicates['candidate_brier']=(W@np.bincount(u,weights=err1))/amount
        replicates['gain_brier']=replicates['rolling_brier']-replicates['candidate_brier']
        replicates['equal_tile_gain']=(W@tile_mean)/m
        if auc0 is not None:
            bp=W@np.bincount(u,weights=y)
            den=bp*(amount-bp)
            for key,v,area in [('rolling_auc',p0,auc0),('candidate_auc',p1,auc1)]:
                mat=pair_matrix(y,v,u,m)
                assert abs(mat.sum()/y.sum()/(len(y)-y.sum())-area)<1e-12
                num=np.sum((W@mat)*W,axis=1)
                replicates[key]=num[den>0]/den[den>0]
            replicates['gain_auc']=replicates['candidate_auc']-replicates['rolling_auc']
    for k,values in replicates.items():out[k+'_lo'],out[k+'_hi']=interval(values)
    return out
def calibration(y,p,tile):
    m,idx=np.unique(tile,return_inverse=True)
    bins=np.searchsorted(np.arange(1,10)/10,p,side='right')
    # Sum signed errors inside bins before taking absolute values for ECE.
    counts=np.bincount(10*idx+bins,weights=p-y,minlength=10*len(m)).reshape(len(m),10)
    return div(abs(counts.sum(axis=0)).sum(),len(y)),counts
def evaluate(y,base,p,ids,tiles,boot):
    result=errors(y,base,p,ids,tiles,boot)
    m,ix=np.unique(tiles,return_inverse=True)
    _,j,n=np.unique(ids,return_inverse=True,return_counts=True)
    a,ca=calibration(y,base,tiles)
    b,cb=calibration(y,p,tiles)
    e0=mean(np.bincount(j,weights=(base-y)**2)/n)if len(y) else None
    e1=mean(np.bincount(j,weights=(p-y)**2)/n)if len(y) else None
    if e0 is not None:assert abs((e0-e1)-result['equal_lake_gain'])<1e-12
    ec=lc=None
    if boot and len(m)>=10:
        W=draws(len(m));total=W@np.bincount(ix)
        ec=(np.abs(W@ca).sum(axis=1)-np.abs(W@cb).sum(axis=1))/total
        by=np.bincount(j,weights=(base-y)**2-(p-y)**2)/n
        group=ix[np.unique(ids,return_index=True)[1]]
        lc=(W@np.bincount(group,weights=by))/(W@np.bincount(group))
    ec0,ec1=interval(ec);lc0,lc1=interval(lc)
    result.update(rolling_ece=a,candidate_ece=b,gain_ece=subtract(a,b),gain_ece_lo=ec0,gain_ece_hi=ec1,
        rolling_equal_lake_brier=e0,candidate_equal_lake_brier=e1,equal_lake_gain_lo=lc0,equal_lake_gain_hi=lc1)
    return result
