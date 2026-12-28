"""Score frozen models only. Bootstrap the same paired predictions by lakes and by tiles."""
import runpy
globals().update({k:v for k,v in runpy.run_path(str(__import__('pathlib').Path(__file__).with_name('AlgaDoc-model.py'))).items() if not k.startswith('_')})
from sklearn.metrics import roc_auc_score,average_precision_score
PAIRS={'optical':['S','rolling','incumbent','tree'],'joint':['optical','weather','S','rolling','incumbent','tree'],'weather':['S','incumbent','rolling'],'S':['rolling']}
GROUP={2:'dev',3:'time',4:'geographic'}
def stats(y,p):
 return dict(brier=float(np.mean((y-p)**2)),log_loss=float(-np.mean(np.log(np.clip(np.where(y,p,1-p),1e-12,1)))),
   mean=float(p.mean()),rate=float(y.mean()),auc=float(roc_auc_score(y,p)) if len(set(y))>1 else None,
   ap=float(average_precision_score(y,p)) if y.sum() else None)
def gains(y,p,groups,seed):
 names=[(n,b) for n,refs in PAIRS.items() for b in refs]
 d=np.column_stack([(y-p[b])**2-(y-p[n])**2 for n,b in names])
 ids,j=np.unique(groups,return_inverse=True)
 count=np.bincount(j)
 summed=np.zeros((len(ids),len(names)))
 np.add.at(summed,j,d)
 per=summed/count[:,None]
 rng=np.random.default_rng(seed)
 draws=rng.multinomial(len(ids),np.full(len(ids),1/len(ids)),size=2000)
 pooled=draws@summed/(draws@count)[:,None]
 macro=draws@per/len(ids)
 low,high=np.quantile(pooled,[.025,.975],axis=0)
 a,b=np.quantile(macro,[.025,.975],axis=0)
 mean=d.mean(axis=0)
 return {n+'-vs-'+r:dict(gain=float(mean[k]),ci95=[float(low[k]),float(high[k])],
  macro_gain=float(per[:,k].mean()),macro_ci95=[float(a[k]),float(b[k])]) for k,(n,r) in enumerate(names)}
def report(t,p):
 y=t['event']
 assert all(np.isfinite(x).all() and ((x>=0)&(x<=1)).all() and len(x)==len(y) for x in p.values())
 return dict(size=nobs(t),metrics={k:stats(y,x) for k,x in p.items()},lake=gains(y,p,t['hydrolakes'],1351),tile=gains(y,p,t['tile'],1541))
def checks(r,fit,name):
 verdict={'fit':fit['lakes']>=20 and fit['n']>=250 and min(fit['positives'],fit['n']-fit['positives'])>=25}
 for part in GROUP.values():
  u=r[part];size=u['size']
  verdict[part+'_volume']=size['lakes']>=20 and size['lake_input_days']>=60 and size['n']>=100
  for ref in PAIRS[name]:
   key=name+'-vs-'+ref
   verdict[part+'_'+key]=u['lake'][key]['gain']>0
   if part!='dev':
    verdict[part+'_CI_'+key]=all(u[g][key]['ci95'][0]>0 and u[g][key]['macro_ci95'][0]>0 for g in ('lake','tile'))
 numerical_pass=all(verdict.values())
 verdict['published_at_issue']=False
 verdict['new_GLCD_water_for_2026']=False
 return dict(numerical_pass=numerical_pass,enabled=all(verdict.values()),failed=[k for k,v in verdict.items() if not v])
def evaluate():
 info=json.loads((here/'AlgaDoc-training.json').read_text())
 for key,sha in info['sha256'].items():assert digest(here/('AlgaDoc-'+key))==sha
 data=load_data()
 specs=json.loads((here/'AlgaDoc-fit-state.json').read_text())['models']
 result={};rows=[];by_lake=[]
 for h in ('14','30'):
  r={}; result[h]=r
  for idx,phase in GROUP.items():
   t=select(data,int(h),idx)
   p={'rolling':t['rolling'],'incumbent':t['incumbent'],'tree':t['olci_free_recent_tree']}
   for name in NAMES:
    spec=specs[name+h]
    p[name]=p_hat(t,spec,verify=True)
    if phase=='dev': assert abs(stats(t['event'],p[name])['brier']-spec['dev_brier'])<1.e-10
   r[phase]=report(t,p)
   mask=t['days']>=2
   r[phase+'_multiday']=report(t[mask],{k:x[mask] for k,x in p.items()})
   mask=(t['published']==1)&(t['in_power_zip']==1)
   r[phase+'_published']=report(t[mask],{k:x[mask] for k,x in p.items()})
   print(h,phase,len(t),len(np.unique(t['hydrolakes'])),{k:round(v['brier'],6) for k,v in r[phase]['metrics'].items()})
   if idx>2:
    rows.extend(zip(t['hydrolakes'],[phase]*len(t),map(iso,t['issue']),t['lead'],t['days'],t['event'],*[x.round(12) for x in p.values()]))
    for i in np.unique(t['hydrolakes']):
     sel=t['hydrolakes']==i
     by_lake.append([i,phase,h,int(sel.sum()),int(t['event'][sel].sum()),*[float(np.mean((t['event'][sel]-x[sel])**2)) for x in p.values()]])
  r['admission']={name:checks(r,info['fit'][h],name) for name in ['optical','joint','weather']}
 save('evaluation',result)
 output('test-predictions',['hydrolakes','test','issue','lead','days','event',*p],rows)
 output('test-lakes',['hydrolakes','test','lead','n','positives',*['brier_'+k for k in p]],by_lake)
if __name__=='__main__':evaluate()
