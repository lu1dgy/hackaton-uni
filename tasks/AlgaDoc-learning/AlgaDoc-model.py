"""A regularised logit update for matched GLCD250-MOD hindcasts. No held-out fitting."""
import runpy
globals().update({k:v for k,v in runpy.run_path(str(__import__('pathlib').Path(__file__).with_name('AlgaDoc-source.py'))).items() if not k.startswith('_')})
from modules.outlook.anomalies import TERMS
from modules.outlook.updated import infer
from scipy.special import expit,logit
from scipy.optimize import minimize
import scipy
from modules.outlook.archive import day,iso
NAMES=['S','optical','weather','joint']
L2=[500.,50.,5.]
def load_data():
 p=here/'AlgaDoc-pairs.npy'
 assert digest(p)==json.loads((here/'AlgaDoc-inputs.json').read_text())['table_sha256']
 return np.load(p,allow_pickle=False,mmap_mode='r')
def select(data,h,split_id):
 return data[(data['lead']==h)&(data['wx_end']>=0)&(data['split']==split_id)]
def log_p(x):return logit(np.clip(x,.01,.99))
def features(t,mode):
 b=log_p(t['recent_season_p'])
 q=np.maximum(.001,t['ref_p80'])
 s=np.maximum(.01,t['recent_season_ratio'])
 vec={'constant':np.ones(len(t)),'rolling_logit':b,'old_minus_rolling':log_p(t['season_p'])-b,
      'all_minus_rolling':log_p(t['recent_rate'])-b,'normalised_median':t['ref_p50']/q,
      'typical_level':np.log(s),'level_shift':np.log((.01+t['season_ratio'])/(.01+s)),
      'season_spread':np.log1p(t['season_sd']/q),'ref_size':np.log1p(t['season_n'])/4,
      'recent_size':np.log1p(t['recent_season_n'])/3,'sin':t['sin'],'cos':t['cos'],
      'latitude':t['latitude']/60}
 if mode in ('optical','joint'):
  r=t['last_ratio']; m=t['ratio_previous_30d']
  a=(t['optical_age']-3)/27
  u=np.log((.03+r)/(.03+s)); v=np.log((.03+m)/(.03+s))
  delta=t['hits_previous_30d']-t['recent_season_p']
  vec.update(last_log_departure=u,window_log_departure=v,age_last=u*a,age_mean=v*a,age=a,
    departure_rate=delta,age_rate=delta*a,count=np.log(t['n_last_30d'])/2,last_event=(r>1).astype(float),
    spatial_cv=np.log1p(t['last_spatial_sd']/(q*(.03+r))),spatial_departure=np.log((.03+t['last_spatial_sd']/q)/(.03+t['season_sd']/q)),
    rise_above_typical=np.maximum(v,0),outlier=np.abs(u-v))
 if mode in ('weather','joint'):vec.update({k:t[k] for k in TERMS})
 X=np.clip(np.column_stack(list(vec.values())),-4,4)
 assert np.isfinite(X).all()
 return b,X,list(vec)
def p_hat(t,spec,verify=False):
 b,x,cols=features(t,spec['mode'])
 assert spec['features']==['offset']+cols
 p=expit(b+x@np.asarray(spec['weights'][1:]))
 assert spec['weights'][0]==1 and spec['intercept']==0
 if verify:
  for j in range(0,len(t),97):
   assert abs(p[j]-infer(spec,[b[j],*x[j]]))<1.e-10
 return p
def nobs(t):
 days={int(d)+j for d,b in zip(t['target_start'],t['day_bits']) for j in range(7) if b&(1<<j)}
 return dict(n=len(t),lakes=len(np.unique(t['hydrolakes'])),tiles=len(np.unique(t['tile'])),issues=len(np.unique(t['issue'])),
    lake_input_days=len(set(zip(t['hydrolakes'],t['last_day']))),input_days=len(np.unique(t['last_day'])),target_days=len(days),
    target_lake_days=int(t['days'].sum()),positives=int(t['event'].sum()),first=iso(t['issue'].min()),last=iso(t['issue'].max()),
    input_start=iso(t['last_day'].min()),input_end=iso(t['last_day'].max()),target_start=iso(min(days)),target_end=iso(max(days)))
def estimate(train,dev,mode):
 b,x,names=features(train,mode)
 y=train['event']
 assert set(y)=={0,1}
 def loss(w):
  z=b+x@w
  return np.logaddexp(0,z).sum()-y@z+lam*(w@w)/2,x.T@(expit(z)-y)+lam*w
 specs=[]
 for lam in L2:
  res=minimize(loss,np.zeros(x.shape[1]),method='L-BFGS-B',jac=True,options={'ftol':1.e-12,'maxiter':300})
  if not res.success:raise ValueError(res.message)
  spec=dict(mode=mode,features=['offset']+names,intercept=0.,weights=[1.,*res.x.tolist()],l2=lam)
  p=p_hat(dev,spec,verify=True)
  spec['dev_brier']=float(np.mean((dev['event']-p)**2))
  specs.append(spec)
 win=min(specs,key=lambda s:s['dev_brier'])
 return win,{str(r['l2']):r['dev_brier'] for r in specs}
def train():
 data=load_data()
 info=dict(fit={},tuning={},sha256={n:digest(here/('AlgaDoc-'+n)) for n in ['pairs.npy','model.py','protocol.md','table.py','evaluate.py']},
  numpy=np.__version__,scipy=scipy.__version__,python=sys.version.split()[0])
 frozen={'scope':'offline_hindcast_only','product':'GLCD250-MOD','enabled':False,'ref_years':[2002,2016],'models':{}}
 for h in (14,30):
  fit=select(data,h,1);dev=select(data,h,2)
  assert fit['target_end'].max()<dev['issue'].min()-32
  assert not (fit['held'].any() or dev['held'].any())
  info['fit'][h]=nobs(fit)
  info['fit'][h]['from_2023']=nobs(fit[fit['issue']>=day('2023-01-01')])
  info['tuning'][h]=dict(size=nobs(dev),losses={})
  for name in NAMES:
   key=name+str(h)
   spec,tune=estimate(fit,dev,name)
   frozen['models'][key]=spec
   info['tuning'][h]['losses'][name]=tune
   print(key,spec['l2'],round(spec['dev_brier'],6))
 save('fit-state',frozen)
 info['sha256']['fit-state.json']=digest(here/'AlgaDoc-fit-state.json')
 save('training',info)
if __name__=='__main__':train()
