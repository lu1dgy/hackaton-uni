"""Offline scene selection for repeat dates from the SAME platform. No download functions."""
import runpy
from pathlib import Path
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-diagnose-v3.py'))).items() if not k.startswith('_')})
v2=module('plan-v2');loader=module('import-v2');audit=module('audit-v2')
import ast,types
HEADER=v2['HEADER']
def check_import(d,path,live=False):
 src=(SRC/'fill_windows.py').read_text() if live else d['core']['fill_windows.py']
 fn=next(f for f in ast.parse(src).body if isinstance(f,ast.FunctionDef) and f.name=='run')
 # Execute only the upstream CSV parser and matching loop, with the path passed explicitly.
 # No task function, executor, project imports or network are reachable.
 def assignment(node,name):return isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name) and node.targets[0].id==name
 assert assignment(fn.body[0],'path')
 boundary=next(j for j,n in enumerate(fn.body) if assignment(n,'points'))
 loop=ast.Module(body=fn.body[1:boundary],type_ignores=[])
 for n in ast.walk(loop):
  assert not isinstance(n,(ast.Import,ast.ImportFrom,ast.FunctionDef,ast.AsyncFunctionDef))
  if isinstance(n,ast.Call):
   target=ast.unparse(n.func)
   assert target in ('len','(ROOT / folder).glob','path.open','list','csv.DictReader',"(ROOT / 'catalogue').glob",'json.loads','gzip.decompress','f.read_bytes','str','utc','scene_file','scene_file(s).exists'),target
 have={o['scene'] for path0,o in d['rows'].items() if path0.startswith('observations/')}
 class InMemory:
  def __truediv__(self,k):
   assert k in ('catalogue','supplement','observations')
   if k=='catalogue':return self
   return types.SimpleNamespace(glob=lambda pattern:[types.SimpleNamespace(read_bytes=lambda o=o:pack({'scene':o['scene']})) for name,o in d['rows'].items() if name.startswith(k+'/')])
  def glob(self,g):assert g=='*.json.gz';return [self]
  def read_bytes(self):
   return gzip.compress(pack([{'id':key,'properties':{'datetime':r[0]}} for key,r in d['catalogue'].items()]),mtime=0)
 def scene_file(s):
  k=s['id']
  if live:return ROOT/'observations'/s['properties']['datetime'][:4]/(k+'.json')
  return types.SimpleNamespace(exists=lambda:k in have)
 env=dict(__builtins__={'len':len,'list':list,'str':str,'OSError':OSError,'ValueError':ValueError},
   path=path,ROOT=ROOT if live else InMemory(),scene_file=scene_file,csv=csv,json=json,gzip=gzip,utc=lambda:dt.date.fromisoformat(d['as_of'][:10]))
 exec(compile(loop,'AlgaDoc-fill-windows-read-only','exec'),env)
 rows=env['ranked'];items=env['items']
 with (HERE/'AlgaDoc-OLCI-scenes.csv').open() as original:assert rows and list(rows[0])==next(csv.reader(original))==HEADER
 assert set(d['previous'][0])==set(HEADER)
 assert len(rows)==len({r['scene'] for r in rows})
 assert [int(r['rank']) for r in rows]==list(range(1,len(rows)+1))
 refused=[]
 if live:
  current=read(DATA/'AlgaDoc-interior.json.gz')
  for r in rows:
   for i in r['hydrolakes'].split():
    assert i in current and sha(pack(current[i][-1]))==d['point_hash']['primary'][i]
 for r in rows:
  k=r['scene'];ids=r['hydrolakes'].split()
  assert len(set(ids))==int(r['unique_ids']) and all(i in d['point_hash']['primary'] for i in ids)
  assert all(q in ('14','30') for q in r['leads'].split())
  assert d['catalogue'][k][2]==r['processing'] and d['catalogue'][k][0]==r['date']
  if k not in items or (live and (ROOT/'supplement'/r['date'][:4]/(k+'.json')).exists()):refused.append(k)
 return dict(sha256=sha(src.encode()),rows=len(rows),accepted=len(rows)-len(refused),rejected=refused,used_network=False)
def shortlist(d,good,checked):
 options,stats,pairs=v2['potential'](d,good,checked)
 options2=defaultdict(dict)
 bank=defaultdict(list)
 for x in good:bank[x.i].append(x)
 for k,ops in options.items():
  for ix,row in ops.items():
   i,t,h=ix
   if row['split']=='excluded' or k[:3]!=row['anchor_scene'][:3]:continue
   seen=sorted((a for a in bank[i] if t-30<=a.date<=t-3 and a.ready<=t),key=order)
   if row['missing']=='target' and (not seen or seen[0].key!=row['anchor_scene']):continue
   if row['missing']=='input' and seen and seen[0].date>=day(row['request_date']):continue
   options2[k][ix]=row
 return options2,Counter(same_platform_candidates=len(options2)),pairs
def gaps(d,good,checked,queue):
 # Only anchors with a documented scene, and no matching request reserved by v1/v2/v3.
 prior={(r['hydrolakes'],day(r['issue']),int(r['lead'])) for r in [*d['requests'],*queue]}
 for data in d.get('other_queues',{}).values():
  prior.update((i,day(date),int(h)) for key,i,date,h in data['requests'])
 occupied={(i,t,h) for i,t,h,v,g in windows(good,day(d['as_of'][:10]))}
 blocked=v2['exclusions'](d)[1]|prior|occupied
 cats=defaultdict(list)
 for k,(date,ready,ver,cl,bbox) in d['catalogue'].items():cats[(day(date),k[:3],ver)].append(bbox)
 bank=defaultdict(list)
 for x in good:bank[x.i].append(x)
 tasks=defaultdict(dict)
 cut=day(d['as_of'][:10])
 for i,obs in sorted(bank.items()):
  if i not in d['point_hash']['primary']:continue
  g=d['point_hash']['primary'][i];pts=d['point_grids'][g];lon,lat=pts[len(pts)//2]
  b,geo,country=group(d,i,g)
  @lru_cache(None)
  def local(u,sat,ver):
   for w,s,e,n in cats.get((u,sat,ver),()):
    if w-6<=lon<=e+6 and s-6<=lat<=n+6 and sum(w<=xx<=e and s<=yy<=n for xx,yy in pts)>=max(3,.25*len(pts)):return True
   return False
  for h in LEADS:
   for y in sorted(obs,key=order):
    if y.grid!=g:continue
    t=sunday(y.date-h);k=(i,t,h);section=partition(t,h,geo)
    if t<FIRST or t+h+9>cut or section=='excluded' or k in blocked:continue
    # An existing later input would win as-of; do not claim a competing earlier candidate.
    most_recent=max((a.date for a in obs if a.ready<=t and t-30<=a.date<=t-3),default=t-31)
    for lo in [t-9,t-16,t-23,t-30]:
     if lo<FIRST or lo<=most_recent:continue
     if any(local(u,y.key[:3],y.ver) for u in range(lo,lo+7)):continue
     key=(section,b,lo,y.key[:3],y.ver)
     tasks[key].setdefault(k,dict(hydrolakes=i,lon=lon,lat=lat,issue=iso(t),lead=h,anchor=y.key,target_date=iso(y.date),country=country))
     break
 clusters=[];details=[];used=set();regions=set();covered=set()
 for rank in range(1,101):
  scores=[]
  for key,items in tasks.items():
   section,b,lo,sat,ver=key
   a=[(ix,r) for ix,r in items.items() if ix not in used and (ix[0],ix[2],section) not in covered]
   if not a:continue
   first=(section,b) not in regions
   score=(len(a)+first*2)*{'geo':3.5,'fit':1.6,'dev':1.,'time':1.3}[section]
   scores.append((score,key,a))
  if not scores:break
  _,key,options=max(scores)
  section,b,lo,sat,ver=key;regions.add((section,b))
  common=dict(rank=rank,split=section,tile=b,satellite=sat,processing=ver,search_from=iso(lo),search_until=iso(lo+6))
  xs=[];ys=[]
  for ix,r in options:
   assert ix not in used and ix not in blocked and ix[1]-30<=lo and lo+6<=ix[1]-3
   used.add(ix);covered.add((ix[0],ix[2],section))
   xs.append(r['lon']);ys.append(r['lat'])
   details.append(dict(**common,**r))
  clusters.append(dict(**common,ids=' '.join(sorted({ix[0] for ix,r in options},key=int)),possible_windows=len(options),
    west=round(min(xs)-.0001,5),south=round(min(ys)-.0001,5),east=round(max(xs)+.0001,5),north=round(max(ys)+.0001,5)))
 return clusters,details
def run(tag,v,where,do_live=True):
 d=read(snapshot(tag));good,nominal,flags,bad,checked=observations(d)
 now=day(d['as_of'][:10]);pairs=windows(good,now)
 # Reuse v2's validated optimisation with the strict local candidate list, without modifying any project module.
 import types
 fn=v2['schedule']
 constrained=types.FunctionType(fn.__code__,dict(fn.__globals__,potential=shortlist),fn.__name__,fn.__defaults__)
 scenes,queue,eff,stats=constrained(d,good,checked,limit=60)
 if not scenes:raise ValueError('No new STAC entries left. Preserve existing queues.')
 hypotheses={(r['hydrolakes'],r['issue'],r['lead']) for r in queue}
 assert len(hypotheses)==len(queue) and all(r['anchor_scene'][:3]==r['candidate_scene'][:3] for r in queue)
 protected=v2['exclusions'](d)[0]
 assert not {r['scene'] for r in scenes}&protected
 primary=out('OLCI-scenes',v,directory=where)
 save_csv(primary,scenes,v2['HEADER'])
 imported=check_import(d,primary)
 assert not imported['rejected']
 if do_live:
  live=check_import(d,primary,True)
  assert not live['rejected'],live
 save_csv(out('OLCI-priority',v,directory=where),queue)
 save_csv(out('OLCI-efficiency',v,directory=where),eff)
 clusters,details=gaps(d,good,checked,queue)
 save_csv(out('OLCI-search',v,directory=where),clusters)
 save_csv(out('OLCI-search-ids',v,directory=where),details)
 recovery,observed,requests=audit['recover'](d,good,pairs)
 save_csv(out('OLCI-recovery',v,directory=where),observed)
 geo=audit['geometry'](d,pairs)
 save_csv(out('OLCI-geometry',v,directory=where),geo)
 old={r['scene']for r in d['previous']}
 prior={k for o in d['other_queues'].values() for k in o['scenes']}
 counts=Counter()
 for r in queue:counts[str(r['lead'])+'_'+r['split']]+=1
 bysection=Counter(str(r['lead'])+'_'+r['split'] for r in details)
 summary=dict(snapshot=tag,asof=d['as_of'],stats=stats,queue_sha256=sha(primary.read_bytes()),importer=imported,
  old_v1_count=len(old),old_v2_count=len(prior),completed_v2=len(prior&checked.keys()),v1=recovery,by_section=counts,
  earlier_v2_same_version_pairs=157,now_same_version_pairs=len(pairs),resolved_by_lead=Counter(p[2] for p in pairs),
  catalogue_queries=len(clusters),search_windows=len(details),search_by_section=bysection,
  search_lakes=len({r['hydrolakes']for r in details}),first_ten=sum(r['windows'] for r in scenes[:10]),
  sites_in_queue=len({r['hydrolakes']for r in queue}),platforms=Counter(r['scene'][:3]for r in scenes))
 save_json(out('OLCI-queue',v,'json',where),summary);print(summary)
 return summary
if __name__=='__main__':run(safe(sys.argv[1]),safe(sys.argv[2]),CACHE)
