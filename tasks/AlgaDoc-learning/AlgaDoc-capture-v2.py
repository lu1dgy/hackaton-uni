"""Local immutable OLCI snapshot. No imports of mutable application modules."""
import os,sys,gzip,hashlib,json,io,csv,datetime as dt,re,zipfile
from pathlib import Path
from collections import Counter,defaultdict
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[1]; SRC=REPO/'modules/outlook'; DATA=SRC/'data'
RESEARCH=Path.home()/'.cache/algadoc/research'; ROOT=RESEARCH/'olci'
CACHE=Path.home()/'.cache/algadoc/parallel/AlgaDoc-learning'
assert Path(os.environ['TMPDIR']).resolve()==CACHE.resolve() and __debug__
def sha(b):return hashlib.sha256(b).hexdigest()
def pack(s):return json.dumps(s,ensure_ascii=False,separators=(',',':'),sort_keys=True,allow_nan=False).encode()
def safe(tag):
 if not re.fullmatch('[a-z0-9-]{1,40}',tag):raise ValueError(tag)
 return tag
def snapshot(tag):return CACHE/('AlgaDoc-OLCI-'+safe(tag)+'.json.gz')
def read(z):return json.loads(gzip.decompress(z.read_bytes()))
def route(s):
 key=s['id'];d=s['properties']['datetime'][:10];assets=s['assets']
 cl=s['properties'].get('eo:cloud_cover')
 patterns=set()
 for k in ('chl-nn','tsm-nn','wqsf','tie-geo-coordinates'):
  u=assets[k]['href'].split('.SEN3')[0].split('/')[-1]
  stamps=re.findall(r'\d{8}T\d{6}',u)
  assert len(stamps)==3 and all(x in key for x in stamps[:2]) and int(assets[k]['file:size'])>0
  patterns.add((str(dt.date.fromisoformat(stamps[2][:8])),u[-6:]))
 assert len(patterns)==1
 created,ver=patterns.pop()
 return [d,created,ver,cl,s['bbox']]
def capture(tag):
 out=snapshot(tag)
 if out.exists():raise FileExistsError('Choose a new tag, no overwrites: '+str(out))
 now=dt.datetime.now(dt.timezone.utc);cut=now.timestamp()
 hashes={}
 def raw(f):
  b=f.read_bytes()
  hashes[('research/'+str(f.relative_to(RESEARCH))) if f.is_relative_to(RESEARCH) else str(f.relative_to(REPO))]=sha(b)
  return b
 def product(k):
  f=DATA/('AlgaDoc-'+k+'.json')
  return json.loads(raw(f) if f.exists() else gzip.decompress(raw(f.with_suffix('.json.gz'))))
 files={f.relative_to(ROOT).as_posix():f for folder in ('observations','supplement') for f in (ROOT/folder).glob('202[3-6]/*.json') if f.stat().st_mtime<=cut}
 items={k:json.loads(raw(f)) for k,f in sorted(files.items())}
 cat={};conflicts=set();queue=set();point_queries=defaultdict(set)
 for f in sorted((ROOT/'catalogue').glob('*.json.gz')):
  if f.stat().st_mtime>cut:continue
  source=json.loads(gzip.decompress(raw(f)))
  who,until=f.name.split('_',1);dates=set()
  cap=6 if until[:10]=='2026-12-27' else 1
  if who in ('1414','9','78','16','1282','1261','792','11','6'):
   cap=6 if until[:10]=='2026-12-27' else 2 if until[5:7]=='06' else 1
  elif until[:10]=='2026-12-27':cap=2
  for row in sorted(source,key=lambda x:x["properties"].get("eo:cloud_cover") or 0):
   when=row['properties']['datetime'][:10]
   if when in dates or row["bbox"][2]-row["bbox"][0]>85:continue
   dates.add(when);queue.add(row['id'])
   if len(dates)>=cap:break
  for s in source:
   if s['properties']['datetime'][:10]<'2023-01-01':continue
   key=s['id'];value=route(s);point_queries[key].add(who)
   if key in cat and value!=cat[key]:conflicts.add(key)
   cat[key]=value
 base=json.loads(raw(RESEARCH/'interior.json'))
 primary=product('interior');other=product('station-interior')
 supp={k:v for k,v in (other|primary).items() if k not in base and v}
 metadata=product('lakes')|product('more-lakes')
 names=product('names')
 for i,x in metadata.items():
  if not x[2] and names.get(i):x[2]=names[i][1]
 def pts(m):return {i:v[-1] if v else [] for i,v in m.items()}
 grids={};sets={};ids={}
 for label,grid in [('base',base),('primary',primary),('supplement',supp)]:
  sets[label]=list(grid)
  ids[label]={}
  for i,g in pts(grid).items():
   h=sha(pack(g));grids[h]=g;ids[label][i]=h
 previous=list(csv.DictReader(io.StringIO(raw(HERE/'AlgaDoc-OLCI-scenes.csv').decode())))
 assert len(previous)==53 and len({r['scene'] for r in previous})==53
 others=list(csv.DictReader(io.StringIO(raw(HERE/'AlgaDoc-OLCI-priority.csv').decode())))
 requests=[p for p in others if p['candidate_scene']]
 assert len(requests)==289
 other_queues={}
 for prior in sorted(HERE.glob('AlgaDoc-OLCI-scenes-*.csv')):
  extra=list(csv.DictReader(io.StringIO(raw(prior).decode())))
  prior_plan=prior.with_name(prior.name.replace('-scenes-','-priority-'))
  if prior_plan.is_file():
   requests_prior=list(csv.DictReader(io.StringIO(raw(prior_plan).decode())))
   other_queues[prior.name]=dict(scenes=[p['scene'] for p in extra],requests=[[p['candidate_scene'],p['hydrolakes'],p['issue'],p['lead']] for p in requests_prior if p.get('candidate_scene')])
 log=raw(RESEARCH/'fill.log').decode().splitlines() if (RESEARCH/'fill.log').is_file() else []
 modules={f:raw(SRC/f).decode() for f in ('fill_windows.py','olci.py','updated.py','prepare.py','fresh.py','supplement.py','footprints.py','extend.py')}
 legacy={}
 for prior in ('warmup-v2','geometry-v2'):
  previous_file=snapshot(prior)
  if not previous_file.exists() or previous_file==out:continue
  older=read(previous_file)
  for label,points in older['point_hash'].items():
   if len(points)==len(ids[label]):continue
   # A size change may be accepted only if the specific ID and grid hash survived.
   kept={k:h for k,h in points.items() if ids[label].get(k)==h}
   legacy[label+'-'+str(len(points))]=dict(hashes=kept,removed_or_changed=len(points)-len(kept),sha256=sha(previous_file.read_bytes()))
 wanted={i for o in items.values() for i,r in o['values'].items() if r[1]>=r[0]>=max(3,.25*r[1]) and .01<=r[2]<=300 and r[5]>0}
 shore={}
 for f in sorted((RESEARCH/'shore').glob('*.json.gz')):
  if f.stat().st_mtime>cut:continue
  source=json.loads(gzip.decompress(raw(f)))
  for feat in source['features']:
   i=str(feat['attributes']['Hylak_id'])
   if i in wanted:
    rings=feat['geometry']['rings']
    assert i not in shore or shore[i][1]==rings
    shore[i]=[f.name,rings]
 data=dict(other_queues=other_queues,legacy=legacy,shore=shore,as_of=now.isoformat(),tag=tag,catalogue=cat,harvest=sorted(queue),queries={k:sorted(v) for k,v in point_queries.items()},ambiguous=sorted(conflicts),rows=items,point_grids=grids,
   point_hash=ids,point_ids=sets,meta={k:v[:3] for k,v in metadata.items()},previous=previous,requests=requests,
   hashes=hashes,core=modules,log=log)
 b=gzip.compress(pack(data),compresslevel=4,mtime=0)
 f=CACHE/(out.name+'.tmp');f.write_bytes(b)
 assert not out.exists()
 f.replace(out)
 print(out.name,len(b),sha(b),now.isoformat(),len(cat),len(conflicts),Counter((k.split('/')[0],o.get('point_version'))for k,o in items.items()),len(primary),len(supp))
if __name__=='__main__':capture(sys.argv[1])
