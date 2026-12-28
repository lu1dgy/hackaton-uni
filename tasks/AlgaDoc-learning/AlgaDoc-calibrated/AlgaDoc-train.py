"""GLCD training only. Never opens any 2022–24 targets, held tile archives or fitted baselines."""
from pathlib import Path
import runpy
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-data.py'))).items()if not k.startswith('__')})
from scipy.optimize import minimize
from scipy.special import expit
from sklearn.metrics import roc_auc_score
PENALTY=.01
ARMS={'calibration':1,'season':8,'full':12}
def examples(h,year):
    t=annual(2019,year,h)
    last=day(f'{year}-12-31')
    chunks=[]
    for i in regular:
        tile,held=spatial(i)
        assert not held
        a=read(i,last)
        # The feature builder never receives any values past the last admissible feature date.
        r=apply['features'](a[a[:,0]<=max(t-GAP)],t,h,product=PRODUCT)
        if not r:continue
        observed,n=outcomes(a,t,h)
        good=r['ok']&(n>=2)
        if not good.any():continue
        target=(observed>r['p80']).astype(int)
        chunks.append(np.column_stack([np.full(len(t),i),np.full(len(t),tile),t,r['last'],target,r['rolling'],r['X']])[good])
    matrix=np.concatenate(chunks)
    assert matrix[:,2].max()+h+6<=last and np.all(matrix[:,3]<=matrix[:,2]-GAP)
    assert not set(matrix[:,1])&tiles(geo+external) and len(np.unique(matrix[:,4]))==2
    return matrix
def fit(a,h,through,k):
    X=a[:,6:6+k]
    y=a[:,4]
    loc,j,count=np.unique(a[:,0],return_inverse=True,return_counts=True)
    w=1/count[j]/len(loc)
    assert np.allclose(np.bincount(j,weights=w),1/len(loc))
    center=w@X
    scale=np.maximum(np.sqrt(w@((X-center)**2)),.05)
    z=np.column_stack([np.ones(len(X)),np.clip((X-center)/scale,-4,4)])
    offset=X[:,0]
    def fun(beta):
        logit=offset+z@beta
        loss=w@(np.logaddexp(0,logit)-y*logit)+.5*PENALTY*(beta[1:]@beta[1:])
        grad=z.T@(w*(expit(logit)-y))
        grad[1:]+=PENALTY*beta[1:]
        return loss,grad
    res=minimize(fun,np.zeros(k+1),method='L-BFGS-B',jac=True,options={'maxiter':500,'ftol':1e-13,'gtol':1e-9})
    assert res.success and np.max(np.abs(res.jac))<1e-5,res.message
    beta=res.x
    model=dict(product=PRODUCT,lead=h,lag=GAP,train_through=f'{through}-12-31',
               features=NAMES[:k],center=center.tolist(),scale=scale.tolist(),
               weights=beta[1:].tolist(),intercept=float(beta[0]),penalty=PENALTY)
    pred=apply['rounded'](expit(offset+z@beta))
    # Compare only algebra here. Training losses are retrospective, never an issue-date prediction.
    p0=a[:,5]
    log=dict(lead=h,through=through,n=len(y),lakes=len(loc),blocks=len(np.unique(a[:,1])),issues=len(np.unique(a[:,2])),
        first=iso(a[:,2].min()),last=iso(a[:,2].max()),last_feature=iso(a[:,3].max()),end_of_last_target=iso(a[:,2].max()+h+6),
        positives=int(y.sum()),prevalence=float(y.mean()),sum_weights=float(w.sum()),steps=int(res.nit),
        max_gradient=float(np.max(np.abs(res.jac))),rolling_brier=float(((y-p0)**2).mean()),
        fitted_brier=float(((y-pred)**2).mean()),fitted_auc=float(roc_auc_score(y,pred)),objective=float(res.fun))
    return model,log
def run():
    locked()
    artifacts={};training=[]
    for end in (2019,2020,2021):
        m={}
        for h in (14,30):
            a=examples(h,end)
            for label,k in ARMS.items():
                weights,stats=fit(a,h,end,k)
                m[label+str(h)]=weights
                training.append(dict(arm=label,**stats))
            print('Train through',end,h,len(a),len(np.unique(a[:,0])),len(np.unique(a[:,1])),flush=True)
        artifacts[str(end)]=m
    write('all-fits',artifacts)
    table('training',training)
    compact=dict(schema='AlgaDoc-glcd-727-v1',enabled=False,product=PRODUCT,source='10.5281/zenodo.22912781',
        scope='retrospective evaluation only',models={str(h):artifacts['2021']['full'+str(h)]for h in (14,30)})
    write('weights',compact)
    write('fit',dict(seal=sha(file('seal.json')),sha256={k:sha(file(k))for k in ('weights.json','all-fits.json','training.csv')}))
if __name__=='__main__':run()
