"""Reconstruct same-product daily records and complete target windows from a frozen snapshot."""
import runpy,math,statistics,itertools
from pathlib import Path
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-capture-v2.py'))).items() if not k.startswith('_')})
from functools import lru_cache
from dataclasses import dataclass
@lru_cache(None)
def day(d):return dt.date.fromisoformat(d).toordinal()
@lru_cache(None)
def iso(t):return dt.date.fromordinal(int(t)).isoformat()
FIRST=day('2023-01-01')
LEADS=(14,30)
def save_json(path,obj):
 pending=CACHE/(path.name+'.new')
 pending.write_text(json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=1,allow_nan=False)+'\n')
 pending.replace(path)
def save_csv(path,rows,header=None):
 pending=CACHE/(path.name+'.new')
 with pending.open('w',newline='') as out:
  w=csv.DictWriter(out,fieldnames=header if header else list(rows[0]))
  w.writeheader();w.writerows(rows)
 pending.replace(path)
def tile(lat,lon):return f'{int((lat+90)//5)}:{int((lon+180)//5)}'
def reserved(block):return int(sha(block.encode())[:8],16)%5==0
def group(d,i,g):
 if i in d['meta']:
  lat,lon,c=d['meta'][i]
 else:
  pts=d['point_grids'][g]
  lon,lat=[statistics.mean(col)for col in zip(*pts)]
  c=''
 b=tile(lat,lon)
 return b,int(reserved(b)),c
def partition(t,h,geo):
 if not geo and t>=FIRST and t+h+6<day('2024-01-01'):return 'fit'
 if not geo and day('2024-02-02')<=t and t+h+6<day('2025-01-01'):return 'dev'
 if t>=day('2025-02-02'):return 'geo' if geo else 'time'
 return 'excluded'
def sunday(t):return t-(t-FIRST)%7
def slices(d):
 # Snapshot geometry is versioned per lake. point_version records the number of IDs, not a grid hash.
 names=d['point_ids'];maps=d['point_hash']
 return {(k,len(names[k])):maps[k] for k in names}|{('base',2144):{i:maps['base'][i] for i in names['base'][:2144]}}
@dataclass(frozen=True)
class Obs:
 i:str
 date:int
 ready:int
 ver:str
 grid:str
 n:int
 total:int
 chl:float
 key:str
 source:str
 point_version:int
 confirmed:bool
 @property
 def series(self):return (self.i,self.ver,self.grid)
def quality(v):
 return len(v)==8 and all(math.isfinite(x)for x in v) and v[1]>=v[0]>=max(3,.25*v[1]) and .01<=v[2]<=300 and v[5]>0
def observations(d,extra_maps=None):
 per_grid=slices(d)
 for version,m in d.get('legacy',{}).items():
  label,n=version.split('-')
  per_grid.setdefault((label,int(n)),m['hashes'])
 if extra_maps:
  for key,m in extra_maps.items():
   if key not in per_grid:per_grid[key]=m
 issues=Counter(); good=[];bad=[];checked=defaultdict(set);nominal=[]
 for path,o in sorted(d['rows'].items()):
  source=path.split('/')[0];key=o['scene'];t=day(o['date'])
  if source=='supplement':label='supplement'
  elif o.get('priority')=='paired future window':label='primary'
  else:label='base'
  size=o.get('point_version',-1)
  gridmap=per_grid.get((label,size),{})
  history=set(o['checked'])
  checked[key]|=history
  c=d['catalogue'].get(key)
  if c is None or key in d['ambiguous']:reason='no_verified_processing'
  elif day(c[0])!=t or day(c[1])<t or c[2] not in ['NT_003','NT_004']:reason='inconsistent_stac'
  else:reason=''
  for i,v in sorted(o['values'].items()):
   issues['retrievals']+=1
   if not quality(v):issues['rejected_quality']+=1;continue
   g=gridmap.get(i,'')
   error=reason
   if i not in history:error='not_checked'
   if not g or g not in d['point_grids'] or len(d['point_grids'][g])!=v[1]:error='grid_unknown_or_mismatch'
   if i in d['point_hash']['primary'] and g and d['point_hash']['primary'][i]!=g:error='grid_changed'
   if not FIRST<=t<=day(d['as_of'][:10]):error='out_of_range'
   raw=Obs(i,t,t+3,'any','any',v[0],v[1],v[2],key,source,size,False)
   nominal.append(raw)
   if error:
    issues[error]+=1;bad.append(dict(hydrolakes=i,date=o['date'],scene=key,reason=error,source=source,point_version=size))
    continue
   ready=max(t+3,day(c[1])+1)
   if ready>day(d['as_of'][:10]):issues['not_ready']+=1;continue
   good.append(Obs(i,t,ready,c[2],g,v[0],v[1],v[2],key,source,size,True))
   issues['accepted_'+source]+=1
 return good,nominal,issues,bad,checked
def by_day(observations):
 bank=defaultdict(lambda:defaultdict(list))
 for o in observations:bank[o.series][o.date].append(o)
 return bank
def choose(options,at):
 # Selection happens as-of; a later processed same-day scene must not displace an available input.
 return min((o for o in options if o.ready<=at),key=lambda x:(-x.n,x.key,x.source),default=None)
def windows(obs,asof):
 result={}
 for series,days in by_day(obs).items():
  i,v,g=series
  for h in LEADS:
   for t in sorted({sunday(x-h) for x in days}):
    if t<FIRST or t+h+6+3>asof:continue
    tar=[u for x in range(t+h,t+h+7) if (u:=choose(days.get(x,()),asof)) is not None]
    if not tar:continue
    prev=[u for x in sorted(days) if x<=t-3 and (u:=choose(days[x],t)) is not None]
    if not prev or prev[-1].date<t-30:continue
    inp=prev[-1]; history=[r for r in prev if r.date<t-30]
    seasonal=[r for r in history if abs(((r.date-(t+h+3)+182.62125)%365.2425)-182.62125)<=28]
    result[(i,t,h,v,g)]=(inp,tar,history,seasonal)
 return result
def pairrows(d,pairs):
 rows=[];queue={s['scene']:s['rank'] for s in d['previous']}
 for (i,t,h,v,g),(x,y,history,seasonal) in sorted(pairs.items(),key=lambda z:(z[0][2],z[0][1],int(z[0][0]))):
  block,held,c=group(d,i,g)
  season=statistics.median(o.chl for o in seasonal) if len(seasonal)>=3 else ''
  rows.append(dict(hydrolakes=i,country=c,tile=block,held=held,split=partition(t,h,held),issue=iso(t),lead=h,processing=v,grid_sha256=g,
   input_date=iso(x.date),input_ready=iso(x.ready),age=t-x.date,input_mg_m3=x.chl,input_n=x.n,input_total=x.total,input_scene=x.key,
   input_grid_size=x.point_version,input_source=x.source,target_start=iso(t+h),target_end=iso(t+h+6),target_days=len(y),
   target_dates=' '.join(iso(o.date) for o in y),target_mg_m3=statistics.median(o.chl for o in y),
   target_n=' '.join(str(o.n) for o in y),target_total=' '.join(str(o.total) for o in y),target_scenes=' '.join(o.key for o in y),
   target_grid_sizes=' '.join(str(o.point_version) for o in y),target_sources=' '.join(o.source for o in y),
   lagged_history_n=len(history),seasonal_n=len(seasonal),seasonal_median_mg_m3=season,
   season_strict_ok=int(len(seasonal)>=12 and len(history)>=60 and history[-1].date-history[0].date>=730),
   ranks_v1=' '.join(sorted({queue[o.key] for o in [x,*y] if o.key in queue},key=int))))
 return rows
def brief(rows):
 return dict(windows=len(rows),lakes=len({r['hydrolakes'] for r in rows}),issue_dates=len({r['issue']for r in rows}),
  lake_inputs=len({(r['hydrolakes'],r['input_date']) for r in rows}),input_dates=len({r['input_date'] for r in rows}),
  target_dates=len({d for r in rows for d in r['target_dates'].split()}),multiday=sum(r['target_days']>=2 for r in rows),
  mixed_grid_sizes=sum(any(int(v)!=r['input_grid_size'] for v in r['target_grid_sizes'].split()) for r in rows),
  held=sum(r['held'] for r in rows),using_supplement=sum('supplement' in (r['input_source']+' '+r['target_sources']) for r in rows),
  seasonal3=sum(r['seasonal_n']>=3 for r in rows),seasonal_strict=sum(r['season_strict_ok'] for r in rows),
  year=Counter(r['issue'][:4] for r in rows),version=Counter(r['processing'] for r in rows))
def preliminary(tag):
 d=read(snapshot(tag));asof=day(d['as_of'][:10])
 good,nominal,c,bad,checked=observations(d)
 pairs=windows(good,asof)
 rows=pairrows(d,pairs)
 previous={s['scene']for s in d['previous']}
 scores={str(h):brief([r for r in rows if r['lead']==h]) for h in LEADS}
 data=dict(as_of=d['as_of'],snapshot_sha256=sha(snapshot(tag).read_bytes()),overall=brief(rows),leads=scores,flags=c,
   scenes_v1_in_original=len(previous&{o['scene'] for k,o in d['rows'].items() if k.startswith('observations/')}),
   raw_windows=len(windows(nominal,asof)))
 print(json.dumps(data,ensure_ascii=False))
 save_csv(HERE/('AlgaDoc-OLCI-'+tag+'.csv'),rows)
 save_json(HERE/('AlgaDoc-OLCI-'+tag+'.json'),data)
if __name__=='__main__':preliminary(safe(sys.argv[1]))
