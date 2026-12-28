"""Read-only checks of saved rows, targets, splits, scene requests and model outputs."""
import runpy
from pathlib import Path
base=Path(__file__).resolve().parent
def module(key):return runpy.run_path(str(base/('AlgaDoc-'+key+'.py')))
table=module('table')
model=module('model')
oc=module('olci')
globals().update({k:v for k,v in table.items() if not k.startswith('_')})
from modules.outlook.updated import infer
from modules.outlook.score import predict
from collections import defaultdict
def read(k):return json.loads((here/('AlgaDoc-'+k+'.json')).read_bytes())
def csv_rows(k):
 with (here/('AlgaDoc-'+k+'.csv')).open() as f:return list(csv.DictReader(f))
def verify_splits(t):
 assert len(set(zip(t['hydrolakes'],t['issue'],t['lead'])))==len(t)
 assert np.all(t['target_start']==t['issue']+t['lead']) and np.all(t['target_end']==t['target_start']+6)
 assert np.all((t['issue']-t['last_day']>=3)&(t['issue']-t['last_day']<=30))
 assert np.all((t['wx_end']==-1)|(t['wx_end']==t['issue']-5))
 assert np.all((t['issue']-day('2018-01-07'))%7==0)
 assert np.all(t['event']==(t['median_mg_m3']>t['ref_p80']))
 assert np.all((t['days']>=1)&(t['days']<=7)&(t['season_n']>=12))
 assert not t['asof_available'].any()
 assert np.array_equal(t['split'],split(t['issue'],t['lead'],t['held'].astype(bool)))
 fit,dev,time,geo=[t[t['split']==k] for k in range(1,5)]
 for early,later in [(fit,dev),(dev,time),(dev,geo)]:
  assert early['target_end'].max()<later['issue'].min()-32
  assert early['target_end'].max()<later['last_day'].min()
 for k in ['hydrolakes','tile']:
  assert not set(geo[k]) & (set(fit[k])|set(dev[k])|set(time[k]))
 assert np.all(geo['held']==1) and np.all(t['held'][np.isin(t['split'],[1,2,3])]==0)
 return dict(geo_lake_overlap=0,geo_tile_overlap=0,history_buffers_days=[int(dev['issue'].min()-fit['target_end'].max()),int(time['issue'].min()-dev['target_end'].max())])
def verify_data(t,z):
 meta=get_meta(z)
 series=0; repeats=0; paired_days=set()
 release=day(json.loads(z.read('zenMOD2'))['metadata']['publication_date'])
 assert t['issue'].max()<release and (t['target_end'].max()<release)
 ids,starts=np.unique(t['hydrolakes'],return_index=True)
 assert (np.diff(starts)>0).all()
 with get_zip(z,'GLCD') as arc,get_zip(z,'measurements') as meas:
  for num,start in enumerate(starts):
   r=t[start:starts[num+1] if num+1<len(starts) else len(t)]
   i=str(ids[num]);coord=meta[i]
   assert np.all(r['hydrolakes']==int(i)) and np.all(r['held']==held(*coord[:2])) and np.all(r['tile']==tile(*coord[:2]))
   a=water(z,arc,meas,i)
   wx=weather(z,i,coord)
   d=a[:,0].astype(int)
   p=np.percentile(a[(d>=day('2002-01-01'))&(d<day('2017-01-01')),1],80)
   assert np.all(r['ref_p80']==p)
   vals=np.full(day('2025-01-01'),np.nan)
   vals[d]=a[:,1]
   days=r['target_start'][:,None]+np.arange(7)
   w=vals[days]; mask=np.isfinite(w)
   assert (mask.sum(axis=1)==r['days']).all()
   assert np.array_equal(mask.dot(2**np.arange(7)),r['day_bits'])
   assert np.array_equal(np.nanmedian(w,axis=1),r['median_mg_m3'])
   assert np.array_equal(vals[r['last_day']],r['last_mg_m3'])
   x=vals[r['issue'][:,None]-np.arange(3,31)]
   assert np.array_equal(r['issue']-3-np.argmax(np.isfinite(x),axis=1),r['last_day'])
   assert np.allclose(np.nanmean(x,axis=1)/p,r['ratio_previous_30d'])
   assert np.array_equal(np.isfinite(x).sum(axis=1),r['n_last_30d'])
   paired_days.update((int(i),int(v)) for v in np.unique(days[mask&(r['issue'][:,None]>=day('2023-01-01'))]))
   # Check real rows from every available phase with as-of truncation. Never inject mock measurements.
   for phase in [1,2,3,4]:
    cand=r[r['split']==phase]
    if not len(cand):continue
    row=cand[len(cand)//2]
    date=int(row['issue'])
    cut=a[d<=date-3]
    xx,valid,_,_=build(cut,coord,[date],int(row['lead']))
    assert valid[0] and np.allclose(xx[0,:len(SEASON+RECENT)],[row[k] for k in SEASON+RECENT],equal_nan=True)
    if row['wx_end']>=0:
     xx=contrasts(wx[0][:date-4-wx[1]],wx[1],[date])
     assert np.allclose(xx[0],[row[k] for k in TERMS])
    repeats+=1
   series+=1
 past=t[t['issue']>=day('2023-01-01')]
 with gzip.open(here/'AlgaDoc-pairs-2023-2024.csv.gz','rt') as f:
  for a,b in zip(csv.DictReader(f),past,strict=True):
   assert (a['hydrolakes'],a['issue'],a['last_day'],a['lead'],a['event'])==(str(b['hydrolakes']),iso(b['issue']),iso(b['last_day']),str(b['lead']),str(b['event']))
   assert abs(float(a['median_mg_m3'])-b['median_mg_m3'])<1e-6
 check_dates=past['last_day']>=day('2023-01-01')
 return dict(hindcast_rows=len(t),lakes=series,post_issue=len(past),post_input_and_target=int(check_dates.sum()),post_lakes=len(np.unique(past['hydrolakes'])),
  post_issues=len(np.unique(past['issue'])),post_target_lake_days=len(paired_days),post_target_dates=len({v for i,v in paired_days}),
  post_input_lake_days=len(set(zip(past['hydrolakes'],past['last_day']))),post_last_dates=len(np.unique(past['last_day'])),
  asof_rows=0,truncation_checks=repeats,post_pair_complete_weather=int((past['wx_end']>=0).sum()),post_multiday=int((past['days']>=2).sum()))
def verify_model(t):
 train=read('training'); evaluation=read('evaluation');models=read('fit-state')
 assert not models['enabled']
 for key,v in train['sha256'].items():assert digest(here/('AlgaDoc-'+key))==v
 lines=csv_rows('test-predictions')
 assert len(lines)==int(((t['wx_end']>=0)&np.isin(t['split'],[3,4])).sum())
 for h in ('14','30'):
  assert not any(s['enabled'] for s in evaluation[h]['admission'].values())
  for part,n in [('time',3),('geographic',4)]:
   r=model['select'](t,int(h),n)
   pred=[x for x in lines if x['lead']==h and x['test']==part]
   assert len(pred)==len(r)
   assert [int(x['event']) for x in pred]==list(r['event'])
   assert [int(x['hydrolakes']) for x in pred]==list(r['hydrolakes'])
   assert [x['issue'] for x in pred]==[iso(d) for d in r['issue']]
   for method,metrics in evaluation[h][part]['metrics'].items():
    scores=np.array([float(x[method]) for x in pred])
    assert abs(np.mean((scores-r['event'])**2)-metrics['brier'])<1e-10
    if method in model['NAMES']:
     spec=models['models'][method+h]
     offset,features,keys=model['features'](r,method)
     # No label or count can affect a prediction.
     without_future=r.copy()
     for key in ['event','days','median_mg_m3','day_bits','target_end','target_start']:without_future[key]=0
     bx,x,_=model['features'](without_future,method)
     assert np.array_equal(bx,offset) and np.array_equal(x,features)
     via_core=[infer(spec,[b,*v]) for b,v in zip(offset,features)]
     assert np.max(np.abs(scores-via_core))<1.e-10
 return dict(test_predictions=len(lines),core_inference_comparisons=4*len(lines),recomputed_brier=28)
def verify_queue(z):
 cat={};seen={};good=defaultdict(set)
 for name in z.namelist():
  if name.startswith('catalogue/'):
   for c in json.loads(gzip.decompress(z.read(name))):cat[c['id']]=c
  if name.startswith('olci/'):
   o=json.loads(z.read(name));seen[o['scene']]=o
   for i,row in o['values'].items():
    if oc['admissible'](row):good[i].add(day(o['date']))
 assert all(not any(17<=x-y<=66 for x in a for y in a) for a in good.values())
 q=csv_rows('OLCI-priority');ids=get_meta(z);planned=set()
 for p in q:
  i=p['hydrolakes'];d=day(p['request_date']);t=day(p['issue']);a=day(p['anchor']);h=int(p['lead'])
  o=seen[p['anchor_scene']]
  assert o['date']==p['anchor'] and oc['admissible'](o['values'][i])
  assert a in good[i] and d not in good[i]
  assert p['processing']=='NT_'+oc['scene'](cat[p['anchor_scene']])[2]
  x,y=(a,d) if p['missing']=='target' else (d,a)
  assert t-30<=x<=t-3 and t+h<=y<=t+h+6<=oc['END']
  key=p['candidate_scene']
  if key:
   planned.add(key)
   assert key not in seen
   lat,lon=ids[i][:2]
   w,s,e,n=cat[key]['bbox']
   assert w<=lon<=e and s<=lat<=n
   date,generated,version=oc['scene'](cat[key])
   assert date==d and p['processing']=='NT_'+version and generated<(t if p['missing']=='input' else oc['CUT'])
 assert planned=={x['scene'] for x in csv_rows('OLCI-scenes')}
 return dict(verified_requests=len(q),catalogue_scenes=len(planned),olci_pairs=0)
if __name__=='__main__':
 assert __debug__
 with check() as z:
  t=model['load_data']()
  results=dict(splits=verify_splits(t),rows=verify_data(t,z),model=verify_model(t),olci=verify_queue(z))
  results['sha256']={p.name:digest(p) for p in sorted(here.glob('AlgaDoc-*')) if p.suffix not in ['.md'] and p.name!='AlgaDoc-verification.json'}
  save('verification',results)
  print({k:v for k,v in results.items() if k!='sha256'})
