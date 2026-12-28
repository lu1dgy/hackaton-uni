"""Generate independent forecasts, without opening labels or previous scores."""
from pathlib import Path
import runpy
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-data.py'))).items() if not k.startswith('__')})
batch=source('candidate')['batch']
D=np.dtype([('id','i4'),('tile','i2'),('held','?'),('issue','i2'),('lead','i1'),('ok','?'),('p80','f8'),('nref','i2'),
    ('age','i2'),('probability','f8'),('rolling','f8'),('season_weight','f4'),('outside_weight','f4'),('season_days','i2'),('odds_shift','f4')])
def matrix(t,h,limits=None):
    arr=np.zeros((len(ids),len(t)),dtype=D).view(np.recarray)
    for key in D.names:
        if D[key].kind=='f':arr[key]=np.nan
    arr.id=np.array(ids)[:,None]
    arr.issue=t;arr.lead=h
    cutoff=t-GAP if limits is None else limits
    for j,i in enumerate(ids):
        arr.tile[j],arr.held[j]=spatial(i)
        history=read(i,max(cutoff))
        v=batch(history,t,h,product='Lakes_cci',limits=limits)
        if v is not None:
            for k,x in v.items():arr[k][j]=x
    assert np.all(np.isfinite(arr.probability)==arr.ok)
    assert np.all(np.isfinite(arr.rolling)==arr.ok)
    assert np.all((arr.probability[arr.ok]>=0)&(arr.probability[arr.ok]<=1))
    assert np.all(arr.age[arr.ok]>=np.broadcast_to(t-cutoff,arr.shape)[arr.ok])
    return arr
def run():
    locked()
    arrays={}
    manifest={}
    for h in (14,30):
        t=np.r_[dates(h),anniversary]
        for k,limit in [('d1458',None),('fixed',freeze(t))]:
            key=k+'_'+str(h)
            v=matrix(t,h,limit)
            arrays[key]=v
            manifest[key]=dict(n=int(v[:,:-1].ok.sum()),anniversary=int(v[:,-1].ok.sum()),expected=len(t[:-1])*len(ids),
                               cutoff=iso(max(t-GAP if limit is None else limit)))
            print(key,manifest[key],flush=True)
        assert np.array_equal(arrays['d1458_'+str(h)].ok,arrays['fixed_'+str(h)].ok)
        assert np.array_equal(arrays['d1458_'+str(h)][:,-1].probability,arrays['fixed_'+str(h)][:,-1].probability,equal_nan=True)
    npz('predictions',**arrays)
    write('prediction-manifest',dict(sha256=sha(file('predictions.npz')),seal=sha(file('seal.json')),forecasts=manifest))
if __name__=='__main__':run()
