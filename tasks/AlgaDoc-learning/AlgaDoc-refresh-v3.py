"""One pass, offline. New suffix = independent release, --replay requires matching saved files."""
from pathlib import Path
import runpy,sys
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-queue-v3.py'))).items() if not k.startswith('_')})
diag=module('diagnose-v3')
def readrows(p):
 with p.open()as f:return list(csv.DictReader(f))
def verify(tag,v,where,plan):
 d=read(snapshot(tag));cut=day(d['as_of'][:10])
 rows=readrows(out('overpass-changes',v,directory=where))
 with zipfile.ZipFile(cap['archive'](tag))as z:
  _,bank,_=diag['feed'](d,z)
  x=json.loads(out('independent',v,'json',where).read_bytes())
  assert len(rows)==x['change']['one_overpass']
  results=list(csv.DictReader(io.StringIO(z.read('outlook.csv').decode('utf-8-sig'))))
  assert sum(any(r['mode'+h] in ('olci','aqua','glcd','recent')for h in ('14','30')) for r in results)==x['production']['published']['water_used']
 assert len({(r['hydrolakes'],r['issue'],r['lead'])for r in rows})==len(rows)
 for r in rows:
  t=day(r['issue']);h=int(r['lead']);i=r['hydrolakes']
  assert t+h+9<=cut
  # Remove all future and unpublished water before choosing inputs.
  past=[a for a in bank[i] if a.ready<=t and a.date<=t-3]
  last=min([a for a in past if a.date>=t-30],key=order)
  assert last.key==r['input_scene'] and last.chl==float(r['input_mg_m3']) and last.ready<=t
  old_dates={a.date for a in past if a.date<t-30 and a.series==last.series and a.key[:3]==last.key[:3]}
  assert len(old_dates)==int(r['previous'])
  targets=[a for a in bank[i] if t+h<=a.date<=t+h+6 and a.ready<=cut and a.series==last.series and a.key[:3]==last.key[:3]]
  y=min(targets,key=lambda a:(abs(a.date-t-h-3),a.date,-a.n,a.key,a.source))
  assert y.key==r['target_scene'] and float(r['target_mg_m3'])==y.chl and int(r['actual_lead'])==y.date-t
  assert abs(float(r['change_mg_m3'])-(y.chl-last.chl))<1e-6
 for k in ('hydrolakes','tile'):
  assert not ({r[k]for r in rows if r['split']=='geo'} & {r[k]for r in rows if r['split']in ('fit','dev','time')})
 for a,b in [('fit','dev'),('dev','time'),('dev','geo')]:
  early=[day(r['target_date'])for r in rows if r['split']==a];late=[day(r['issue'])for r in rows if r['split']==b]
  if early and late:assert max(early)<min(late)-30
 check=dict(confirmed_overpasses=len(rows),leakage_checks=len(rows),spatial_overlap=0)
 if plan:
  ss=readrows(out('OLCI-scenes',v,directory=where));queue=readrows(out('OLCI-priority',v,directory=where))
  gaps=readrows(out('OLCI-search-ids',v,directory=where))
  used=set();released=set();available=observations(d)[0];observed={(a.key,a.i):a for a in available}
  prior_scenes={r['scene']for r in d['previous']}|{k for entries in d['other_queues'].values()for k in entries['scenes']}
  assert not {r['scene']for r in ss}&prior_scenes
  for r in queue:
   i=r['hydrolakes'];t=day(r['issue']);h=int(r['lead']);k=r['candidate_scene']
   assert (i,t,h) not in used;used.add((i,t,h));released.add(k)
   a=observed[r['anchor_scene'],i]
   date,ready,version,cloud,(w,s,e,n)=d['catalogue'][k]
   assert a.key[:3]==k[:3] and a.ver==version and r['grid_sha256']==a.grid
   pts=d['point_grids'][a.grid]
   assert sum(w<=xx<=e and s<=yy<=n for xx,yy in pts)>=max(3,.25*len(pts))
   if r['missing']=='input':assert t-30<=day(date)<=t-3 and day(ready)<t and t+h<=a.date<=t+h+6
   else:assert t-30<=a.date<=t-3 and a.ready<=t and t+h<=day(date)<=t+h+6
  assert released=={r['scene'] for r in ss} and len(used)==sum(int(r['windows']) for r in ss)
  for r in gaps:
   i=r['hydrolakes'];t=day(r['issue']);h=int(r['lead']);o=observed[r['anchor'],i]
   assert (i,t,h)not in used;used.add((i,t,h))
   assert t-30<=day(r['search_from'])<=day(r['search_until'])<=t-3 and t+h<=o.date<=t+h+6
   assert r['satellite']==o.key[:3] and r['processing']==o.ver
  check.update(scenes=len(ss),prior_scene_overlap=0,candidate_windows=len(queue),search_windows=len(gaps))
 for name,digest in json.loads((HERE/'AlgaDoc-OLCI-verification-v2.json').read_bytes())['sha256'].items():assert sha((HERE/name).read_bytes())==digest
 return check
def launch(tag,version,plan=False,replay=False):
 assert version=='v3' or version.startswith('v3-')
 area=CACHE/('AlgaDoc-v3-stage-'+version)
 area.mkdir(exist_ok=True)
 if replay:assert cap['archive'](tag).exists()and snapshot(tag).exists()
 else:assert not out('independent',version,'json').exists() and not out('OLCI-scenes',version).exists()
 cap['freeze'](tag)
 summary=diag['run'](tag,version,area)
 if plan:run(tag,version,area,do_live=not replay)
 check=verify(tag,version,area,plan)
 files=sorted(p for p in area.iterdir() if p.name.startswith('AlgaDoc-') and p.name.endswith(('-'+version+'.csv','-'+version+'.json')) and '-receipt-' not in p.name and (plan or '-OLCI-' not in p.name))
 receipt=out('receipt',version,'json',area)
 save_json(receipt,dict(snapshot=tag,checks=check,outputs={p.name:sha(p.read_bytes()) for p in files},source_sha256=summary['source_sha256'],extra_sha256=summary['extra_sha256'],
    code={p.name:sha(p.read_bytes())for p in HERE.glob('AlgaDoc-*-v3.py')}))
 if replay:
  for p in [*files,receipt]:assert p.read_bytes()==(HERE/p.name).read_bytes(),p.name
  print('Bitwise repeat:',len(files),'files and receipt')
 else:
  for p in [*files,receipt]:assert not (HERE/p.name).exists(),p.name
  for p in sorted([*files,receipt],key=lambda p:'-scenes-' in p.name):p.replace(HERE/p.name)
 print(check)
if __name__=='__main__':launch(safe(sys.argv[1]),safe(sys.argv[2]),'--plan' in sys.argv,'--replay' in sys.argv)
