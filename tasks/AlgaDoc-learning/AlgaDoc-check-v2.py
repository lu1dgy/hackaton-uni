"""Read-only verification against the snapshot. Independent calendar iteration and eligibility checks."""
import runpy
from pathlib import Path
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-import-v2.py'))).items() if not k.startswith('_')})
def csv_in(p):
 with p.open()as f:return list(csv.DictReader(f))
def fpath(name,v,where=HERE,ext='csv'):return where/('AlgaDoc-OLCI-'+name+'-'+v+'.'+ext)
def queuecheck(d,v,where):
 selected=fpath('scenes',v,where);table=csv_in(selected);plan=csv_in(fpath('priority',v,where))
 report=json.loads(fpath('import',v,where,'json').read_bytes())
 assert report['queue_sha256']==sha(selected.read_bytes())
 assert not check_import(d,selected)['rejected']
 denied,active=exclusions(d)
 keys={r['scene'] for r in table}
 assert not keys&denied
 seen=defaultdict(list);units=set();good=observations(d)[0]
 full=windows(good,day(d['as_of'][:10]))
 anchors={(r.key,r.i):r for r in good}
 protected={(i,t,h)for i,t,h,v0,g in full}|active
 for r in plan:
  i=r['hydrolakes'];t=day(r['issue']);h=int(r['lead']);k=r['candidate_scene']
  seen[k].append(r)
  assert (i,t,h)not in units and (i,t,h)not in protected
  units.add((i,t,h))
  assert k in keys and k not in {o['scene']for o in d['rows'].values()}
  assert k not in {q['scene'] for q in d['previous']} and k not in d['harvest']
  a=anchors[r['anchor_scene'],i]
  date,created,ver,cloud,(w,s,e,n)=d['catalogue'][k]
  x=day(date)
  assert (date,ver)==(r['request_date'],r['processing']) and ver==a.ver
  assert a.grid==d['point_hash']['primary'][i]==r['grid_sha256']
  grid=d['point_grids'][a.grid]
  covered=sum(w<=x0<=e and s<=y<=n for x0,y in grid)
  assert covered==int(r['bbox_points']) and covered>=max(3,.25*len(grid))
  if r['missing']=='target':
   assert t-30<=a.date<=t-3 and a.ready<=t and t+h<=x<=t+h+6
  else:
   assert t-30<=x<=t-3 and day(created)<t and t+h<=a.date<=t+h+6
  assert t+h+9<=day(d['as_of'][:10])
  b,held,country=group(d,i,a.grid)
  assert b==r['tile'] and int(r['held'])==held and r['split']==partition(t,h,held)
 for row in table:
  options=seen[row['scene']]
  assert int(row['windows'])==len(options)
  assert {r['hydrolakes'] for r in options}==set(row['hydrolakes'].split())
  assert {r['lead'] for r in options}==set(row['leads'].split())
  assert {r['missing'] for r in options}==set(row['roles'].split())
  assert all(row['rank']==r['rank'] for r in options)
 assert sum(r['split']!='excluded' for r in plan)==report['stats']['optimum']
 return dict(scene_count=len(table),unique_future_opportunities=len(units),overlap_old53=0,overlap_reserved=0,overlap_completed=0)
def verify_windows(d,rows):
 now=day(d['as_of'][:10]);bucket=defaultdict(list)
 maps=slices(d)
 for key,m in d.get('legacy',{}).items():
  label,num=key.split('-');maps.setdefault((label,int(num)),m['hashes'])
 for path,o in d['rows'].items():
  key=o['scene']
  if key not in d['catalogue'] or key in d['ambiguous']:continue
  date,created,version,_,_=d['catalogue'][key]
  assert date==o['date']
  when=day(date);ready=max(when+3,day(created)+1)
  if ready>now or when<FIRST or version not in ('NT_003','NT_004'):continue
  label='supplement' if path.startswith('supplement/') else 'primary' if o.get('priority')=='paired future window' else 'base'
  lookup=maps.get((label,o['point_version']),{})
  for i,r in o['values'].items():
   if i not in lookup or i not in o['checked']:continue
   g=lookup[i]
   if d['point_hash']['primary'].get(i,g)!=g or len(d['point_grids'][g])!=r[1]:continue
   if not 3<=r[0]<=r[1] or r[0]*4<r[1] or r[2]<.01 or r[2]>300 or r[5]<=0 or not all(map(math.isfinite,r)):continue
   bucket[i,version,g].append((when,ready,-r[0],key,r[2]))
 expected=set()
 index={(r['hydrolakes'],day(r['issue']),int(r['lead']),r['processing'],r['grid_sha256']):r for r in rows}
 assert len(index)==len(rows)
 for (i,v,g),observed in bucket.items():
  if len(observed)<2:continue
  for t in range(FIRST,now-14-8,7):
   # Only water already available on issue day can affect any part of the feature vector.
   before=[x for x in observed if x[1]<=t and t-30<=x[0]<=t-3]
   if not before:continue
   chosen=min(before,key=lambda x:(-x[0],x[2],x[3]))
   for h in LEADS:
    if t+h+6>now-3:continue
    future={}
    for obs in sorted(observed,key=lambda x:(x[2],x[3])):
     if t+h<=obs[0]<=t+h+6:future.setdefault(obs[0],obs)
    if not future:continue
    k=(i,t,h,v,g);expected.add(k);r=index[k]
    assert r['input_scene']==chosen[3] and day(r['input_ready'])==chosen[1] and float(r['input_mg_m3'])==chosen[4]
    assert int(r['target_days'])==len(future)
    assert r['target_dates'].split()==[iso(x)for x in sorted(future)]
    assert r['target_scenes'].split()==[future[x][3]for x in sorted(future)]
    assert float(r['target_mg_m3'])==statistics.median(z[4] for z in future.values())
    assert day(r['input_date'])==chosen[0] and int(r['age'])==t-chosen[0]
    prior={x[0]for x in observed if x[1]<=t and x[0]<t-30}
    seasonal=[a for a in prior if abs((a-(t+h+3)+182.62125)%365.2425-182.62125)<=28]
    assert len(seasonal)==int(r['seasonal_n']) and len(prior)==int(r['lagged_history_n'])
    assert partition(t,h,bool(int(r['held'])))==r['split']
 assert expected==set(index)
 for k in ('tile','hydrolakes'):
  train={r[k] for r in rows if r['split'] in ('fit','dev','time')}
  test={r[k] for r in rows if r['split']=='geo'}
  assert not train&test
 for a,b in [('fit','dev'),('dev','time'),('dev','geo')]:
  prev=[day(r['target_end']) for r in rows if r['split']==a]
  following=[day(r['issue']) for r in rows if r['split']==b]
  if prev and following:assert max(prev)<min(following)-30
 return len(index)
def run(tag,version='v2',where=HERE):
 d=read(snapshot(tag)); rows=csv_in(fpath('pairs',version,where))
 audited=json.loads(fpath('audit',version,where,'json').read_bytes())
 assert sha(snapshot(tag).read_bytes())==audited['sha256']
 n=verify_windows(d,rows)
 assert n==audited['overall']['windows']
 recovery=csv_in(fpath('recovery',version,where))
 requests=csv_in(fpath('requests',version,where))
 assert len(recovery)==53 and len(requests)==289
 assert sum(int(r['unique_credit']) for r in recovery)==audited['first_queue']['new_windows_vs_no_53']
 assert sum(int(r['exact'])for r in recovery)==sum(r['status']=='exact_scene'for r in requests)
 assert {r['scene'] for r in recovery}=={r['scene'] for r in d['previous']}
 old=json.loads((HERE/'AlgaDoc-verification.json').read_bytes())['sha256']
 assert all(sha((HERE/name).read_bytes())==checksum for name,checksum in old.items())
 result=dict(verified_pairs=n,v1_hashes=len(old),checked_recovery=53,checked_requests=289,same_grid=True,
   geo_train_id_overlap=0,geo_train_tile_overlap=0,leakage_checks=n)
 if fpath('scenes',version,where).exists():result['queue']=queuecheck(d,version,where)
 print(result)
 return result
if __name__=='__main__':
 tag=safe(sys.argv[1]);version=safe(sys.argv[2]) if len(sys.argv)>2 else 'v2'
 if '--queue-only' in sys.argv:print(queuecheck(read(snapshot(tag)),version,CACHE))
 else:run(tag,version)
