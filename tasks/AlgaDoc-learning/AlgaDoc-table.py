"""Recreate historical pairs without fitting or scoring a new model."""
import runpy
globals().update({k:v for k,v in runpy.run_path(str(__import__('pathlib').Path(__file__).with_name('AlgaDoc-source.py'))).items() if not k.startswith('_')})
from modules.outlook.modelfeatures import build,NAMES,SEASON,RECENT
from modules.outlook.features import bounds
from modules.outlook.anomalies import TERMS,contrasts,probability
from modules.outlook.score import predict
from modules.outlook.updated import MIN_AGE
from modules.outlook.archive import EPOCH
assert MIN_AGE['glcd']==3
# 0 = unused, 1 = fit, 2 = development, 3 = time, 4 = geography.
def split(d,h,geo):
 end=d+h+6
 return np.select([(~geo)&(end<day('2023-07-01')),
   (~geo)&(d>=day('2023-08-01'))&(end<day('2024-01-01')),
   (~geo)&(d>=day('2024-02-02')),geo&(d>=day('2024-02-02'))],[1,2,3,4],0)
def water(z,arc,meas,i):
 if i in arc.namelist():
  a=np.frombuffer(arc.read(i),'<f4').reshape(3,-1).T.astype(float)
  actual=np.array([[day(r[0]),r[3],r[4]] for r in json.loads(meas.read('glcd/'+i))],dtype='f4')
  assert np.array_equal(actual,a[a[:,0]>=day('2023-01-01')])
 else:
  with np.load(io.BytesIO(z.read('modis/'+i+'.npz')),allow_pickle=False) as file:
   raw=file['days'].astype(float)
  cutoff=max(3,np.ceil(np.percentile(raw[raw[:,0]<day('2017-01-01'),3],95)/10))
  a=raw[raw[:,3]>=cutoff,:3]
  a[:,1:]=a[:,1:].round(5)
  a=a.astype('f4').astype(float)
 assert np.all(np.diff(a[:,0])>0) and np.isfinite(a).all() and (a[:,1:]>=0).all()
 assert a[-1,0]<=day('2024-12-31')
 return a
def weather(z,i,meta):
 key='power/'+i+'.npz'
 if key not in z.NameToInfo:return None
 with np.load(io.BytesIO(z.read(key)),allow_pickle=False) as f:
  att=json.loads(str(f['meta']))
  a=f['data'].astype(float)
  assert np.allclose(meta[:2],att['point'][1::-1],rtol=0,atol=.00051),(i,meta[:2],att)
  t=day(att['start'])
  assert a.shape==(day(att['end'])-t+1,7) and not (a==-999).any()
  return a[:day('2025-01-01')-t,:6],t
def frozen(model,X):
 # The application's scorer casts feature values to float32.
 data=X[:,[NAMES.index(k) for k in model['features']]].astype('f4').astype(float)
 v=np.full(len(data),model['base'])
 def add(tree,j,idx):
  row=tree[j]
  if len(row)==1:
   v[idx]+=row[0]
   return
  k,f,l,r,miss=row
  x=data[idx,k]
  left=np.where(np.isnan(x),bool(miss),x<=f)
  if left.any(): add(tree,l,idx[left])
  if not left.all():add(tree,r,idx[~left])
 for tree in model['trees']:add(tree,0,np.arange(len(data)))
 p=1/(1+np.exp(-model['intercept']-model['slope']*v))
 for j in range(0,len(p),1500):
  assert abs(p[j]-predict(model,dict(zip(NAMES,X[j]))))<1e-9
 return p
INDEX='hydrolakes tile held published in_power_zip issue lead split last_day wx_end target_start target_end days day_bits event asof_available'.split()
REALS=['last_mg_m3','median_mg_m3']+SEASON+RECENT+TERMS+['rolling','incumbent','olci_free_recent_tree']
DTYPE=np.dtype([(n,'<i4') for n in INDEX]+[(n,'<f8') for n in REALS])
def one(i,coord,a,wx,h,pub,pubwx,report):
 geo=bool(held(*coord[:2]))
 t=np.arange(day('2018-01-07'),day('2025-01-01')-h-6,7)
 after=t>=day('2023-01-01')
 y,n=bounds(a,t,h)
 b=build(a,coord,t,h)
 last=np.searchsorted(a[:,0],t-3,side='right')-1
 mask=(last>=0)&(a[last,0]>=t-30)
 enough=b[1] if b else np.zeros(len(t),bool)
 keep=mask&enough&(n>0)
 report.extend([int(g.sum()) for g in (after,after&~enough,after&enough&~mask,after&enough&mask&(n==0),after&keep)])
 if not keep.any():
  report.extend([0,0])
  return None
 X,_,p80,_=b
 ref=a[(a[:,0]>=day('2002-01-01'))&(a[:,0]<day('2017-01-01'))]
 assert p80==np.percentile(ref[:,1],80)
 ix=last[keep];d=t[keep];X=X[keep]
 season_recent=X[:,:len(SEASON+RECENT)]
 assert np.isfinite(season_recent[:,:-1]).all()
 assert (d-a[ix,0]==X[:,NAMES.index('optical_age')]).all()
 w=contrasts(*wx,d) if wx else np.full((len(d),len(TERMS)),np.nan)
 good=np.isfinite(w).all(axis=1)
 report.extend([int((good&(d>=day('2023-01-01'))).sum()),int(((n[keep]>=2)&(d>=day('2023-01-01'))).sum())])
 days=d[:,None]+h+np.arange(7)
 flags=np.isin(days,a[:,0])
 assert np.all(flags.sum(axis=1)==n[keep])
 # Recompute an example per lake and lead, physically removing all future water and weather.
 j=len(d)//2
 cut=build(a[a[:,0]<=d[j]-3],coord,[d[j]],h)[0][0]
 assert np.allclose(X[j],cut,equal_nan=True)
 if wx and good[j]:
  assert np.allclose(w[j],contrasts(wx[0][:d[j]-4-wx[1]],wx[1],[d[j]])[0])
 assert y[keep][j]==np.median(a[np.isin(a[:,0],days[j]),1])
 out=np.empty(len(d),dtype=DTYPE)
 fields=[int(i),tile(*coord[:2]),geo,pub,pubwx,d,h,split(d,h,np.full(len(d),geo)),a[ix,0],np.where(good,d-5,-1),
         d+h,d+h+6,n[keep],flags.dot(1<<np.arange(7)),y[keep]>p80,0,a[ix,1],y[keep],*season_recent.T,*w.T]
 for k,v in zip(INDEX+REALS[:-3],fields,strict=True):out[k]=v
 out['rolling']=np.round(out['recent_season_p'],5)
 out['incumbent']=out['rolling']
 out['olci_free_recent_tree']=np.nan
 return out
def export(t):
 name='AlgaDoc-pairs-2023-2024.csv.gz'
 f=tmp/name
 cols=list(t.dtype.names)
 dates={'issue','last_day','wx_end','target_start','target_end'}
 def fmt(x,k):
  if k in dates:return iso(x) if x>=0 else ''
  if k in INDEX:return str(int(x))
  return format(x,'.12g') if np.isfinite(x) else ''
 with f.open('wb') as raw,gzip.GzipFile(filename='',fileobj=raw,mode='wb',compresslevel=4,mtime=0) as out:
  out.write((','.join(cols)+'\n').encode())
  for row in t[t['issue']>=day('2023-01-01')].tolist():
   out.write((','.join(fmt(x,k) for k,x in zip(cols,row))+'\n').encode())
 f.replace(here/name)
def assemble():
 with check() as z,get_zip(z,'GLCD') as arc,get_zip(z,'measurements') as meas:
  m=json.loads(manifest.read_text())
  meta=get_meta(z)
  ids=set(arc.namelist())|{Path(n).stem for n in z.namelist() if n.startswith('modis/')}
  active=json.loads(z.read('anomalies.json'))
  trees=json.loads(gzip.decompress(z.read('GLCD-models.json.gz')))
  validation=json.loads(z.read('GLCD-validation.json'))
  assert not any(validation['power'+h]['enabled'] for h in ('14','30'))
  assert not active['glcd14']['enabled'] and active['glcd30']['enabled']
  published=list(csv.DictReader(io.StringIO(z.read('outlook.csv').decode('utf-8-sig'))))
  assert all(r['issue_UTC']=='2026-12-27' for r in published)
  assert set(arc.namelist())<={r['hydrolakes'] for r in published}
  coverage=list(csv.DictReader(io.StringIO(z.read('coverage.csv').decode('utf-8-sig'))))
  rows=[]; log=[]
  for i in sorted(ids,key=int):
   a=water(z,arc,meas,i)
   wx=weather(z,i,meta[i])
   dates=a[a[:,0]>=day('2023-01-01'),0]
   for h in (14,30):
    stat=[i,*meta[i][:3],int(i in arc.NameToInfo),int(wx is not None),int(i in m['published_power']),int(held(*meta[i][:2])),
          len(dates),iso(dates.min()) if len(dates) else '',iso(dates.max()) if len(dates) else '',h]
    block=one(i,meta[i],a,wx,h,i in arc.NameToInfo,i in m['published_power'],stat)
    if block is not None:rows.append(block)
    log.append(stat)
  data=np.concatenate(rows)
  for h in (14,30):
   k=data['lead']==h
   model=trees['recent'+str(h)]
   data['olci_free_recent_tree'][k]=frozen(model,np.column_stack([data[n][k] for n in SEASON+RECENT]))
   spec=active['glcd'+str(h)]
   if spec['enabled']:
    assert spec['terms']==TERMS and spec['year']==2023
    # Apply forecast.py logic to the GLCD branch only. No substitution of CCI probabilities.
    g=k&(data['wx_end']>=0)
    data['incumbent'][g]=[round(probability(b,x,spec['weights']),5) for b,x in zip(data['rolling'][g],np.column_stack([data[n][g] for n in TERMS]).round(5))]
  output('GLCD-coverage','hydrolakes lat lon country published weather in_power_zip held lake_days_2023_24 first last lead issues no_ref no_recent no_target paired paired_power multiday'.split(),log)
  print('all pairs',len(data),'post',sum(data['issue']>=day('2023-01-01')))
  for h in [14,30]:
   for split_id in range(1,5):
    x=data[(data['lead']==h)&(data['split']==split_id)&(data['wx_end']>=0)]
    print(h,split_id,len(x),len(set(x['hydrolakes'])),len(set(x['issue'])))
  f=tmp/'AlgaDoc-pairs.npy'
  np.save(f,data,allow_pickle=False)
  f.replace(here/f.name)
  export(data)
  save('inputs',dict(source_sha256=m['sha256'],table_sha256=digest(here/f.name),dtype=data.dtype.descr,
   active_modes={h:dict(Counter(r['mode'+h] for r in published if r['product'+h]=='GLCD250-MOD')) for h in ('14','30')},
   published_outlook=len(published),coverage_lines=len(coverage),published_lakes=len(arc.namelist()),local_lakes=len(ids),
   data_available_historically=0,asof_reason='GLCD250-MOD Part 2 publication 2026-10-02, after all complete target windows.'))
if __name__=='__main__':assemble()
