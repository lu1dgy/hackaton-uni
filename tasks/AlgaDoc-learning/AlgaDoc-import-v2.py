"""Dry-run only the read/selection prefix of the frozen fill_windows.run. Stops before loading grids."""
import ast,types,runpy
from pathlib import Path
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-plan-v2.py'))).items() if not k.startswith('_')})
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
   assert target in ('path.open','list','csv.DictReader',"(ROOT / 'catalogue').glob",'json.loads','gzip.decompress','f.read_bytes','str','utc','scene_file','scene_file(s).exists'),target
 have={o['scene'] for path0,o in d['rows'].items() if path0.startswith('observations/')}
 class InMemory:
  def __truediv__(self,k):assert k=='catalogue';return self
  def glob(self,g):assert g=='*.json.gz';return [self]
  def read_bytes(self):
   return gzip.compress(pack([{'id':key,'properties':{'datetime':r[0]}} for key,r in d['catalogue'].items()]),mtime=0)
 def scene_file(s):
  k=s['id']
  if live:return ROOT/'observations'/s['properties']['datetime'][:4]/(k+'.json')
  return types.SimpleNamespace(exists=lambda:k in have)
 env=dict(__builtins__={'list':list,'str':str,'OSError':OSError,'ValueError':ValueError},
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
def create(tag,version='v2',location=HERE,live=True):
 d=read(snapshot(tag));good,_,_,_,checked=observations(d)
 rows,plan,track,stats=schedule(d,good,checked)
 path=CACHE/('AlgaDoc-OLCI-pending-'+version+'.csv')
 save_csv(path,rows,HEADER)
 frozen=check_import(d,path);assert not frozen['rejected']
 current=check_import(d,path,True) if live else None
 if current and current['rejected']:raise ValueError('Re-snapshot. Published cache moved: '+str(current['rejected']))
 queue={r['scene'] for r in rows}
 assert not (queue&exclusions(d)[0])
 assert len(plan)==len({(r['hydrolakes'],r['issue'],r['lead']) for r in plan})
 assert len(plan)==sum(int(r['windows']) for r in rows)
 summary=dict(snapshot=tag,asof=d['as_of'],stats=stats,calendar=Counter(r['split'] for r in plan),
  role=Counter(r['missing'] for r in plan),year=Counter(r['issue'][:4] for r in plan),
  lead=Counter(r['lead']for r in plan),spatial=Counter(r['spatial_support']for r in plan),
  held_out_tiles=sorted({r['tile'] for r in plan if r['split']=='geo'}),
  first10=sum(r['windows'] for r in rows[:10]),first20=sum(r['windows'] for r in rows[:20]),
  active_excluded=len(exclusions(d)[0]),importer=frozen,live_importer=current,queue_sha256=sha(path.read_bytes()))
 save_csv(location/('AlgaDoc-OLCI-priority-'+version+'.csv'),plan)
 save_csv(location/('AlgaDoc-OLCI-efficiency-'+version+'.csv'),track)
 save_json(location/('AlgaDoc-OLCI-import-'+version+'.json'),summary)
 path.replace(location/('AlgaDoc-OLCI-scenes-'+version+'.csv'))
 print(summary)
if __name__=='__main__':
 tag=safe(sys.argv[1]);version=safe(sys.argv[2]) if len(sys.argv)>2 else 'v2'
 create(tag,version,CACHE if '--dry' in sys.argv else HERE,'--frozen' not in sys.argv)
