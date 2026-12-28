"""Greedy marginal coverage of new lake/issue/lead tuples with one missing scene per tuple."""
import runpy
from pathlib import Path
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-windows-v2.py'))).items() if not k.startswith('_')})
from collections import defaultdict,Counter
HEADER='rank scene date processing cloud_pct unique_ids windows hydrolakes leads roles'.split()
def passkey(k):return k[:3],k[-8:]
def supplement_guard(d):
 # supplement.olci selects one catalogue item per regional seed, with no saved STAC list.
 # Conservatively avoid its whole query interval where a supplementary seed may intersect.
 groups=defaultdict(list)
 for i in d['point_ids']['supplement']:
  pts=d['point_grids'][d['point_hash']['supplement'][i]]
  if not pts:continue
  x,y=pts[len(pts)//2]
  groups[int((x+180)//8),int((y+90)//7)].append((x,y))
 anchors=[v[0] for v in groups.values()]
 dates=[day(s) for s in ('2026-12-27','2026-07-12','2025-04-24','2024-09-05','2023-06-27')]
 return {s for s,(date,created,ver,cloud,(w,b,e,n)) in d['catalogue'].items() if any(l-18<=day(date)<=l for l in dates) and any(w<=x<=e and b<=y<=n for x,y in anchors)}
def exclusions(d):
 used={o['scene'] for o in d['rows'].values()}
 old={s['scene'] for s in d['previous']}
 pending={s['scene'] for s in d['previous']}-{o['scene'] for k,o in d['rows'].items() if k.startswith('observations/')}
 reserved={(r['hydrolakes'],day(r['issue']),int(r['lead'])) for r in d['requests'] if r['candidate_scene'] in pending}
 for q in d.get('other_queues',{}).values():
  old.update(q['scenes'])
  pending.update(set(q['scenes'])-used)
  reserved.update((i,day(date),int(h)) for key,i,date,h in q['requests'] if key in pending)
 # Also protect unlisted, incidental windows that a pending v1 scene could plausibly satisfy.
 if pending:
  asof=day(d['as_of'][:10]);bank=by_day(observations(d)[0])
  for key in pending:
   if key not in d['catalogue']:continue
   dat,created,ver,cl,(w,s,e,n)=d['catalogue'][key];x=day(dat)
   for (i,v,g),daily in bank.items():
    if v!=ver or d['point_hash']['primary'].get(i)!=g:continue
    pts=d['point_grids'][g]
    if not w-6<=pts[0][0]<=e+6 or not s-6<=pts[0][1]<=n+6:continue
    if sum(w<=a<=e and s<=b<=n for a,b in pts)<max(3,.25*len(pts)):continue
    for h in LEADS:
     t=sunday(x-h)
     if any(t-30<=u<=t-3 and choose(events,t) for u,events in daily.items()):reserved.add((i,t,h))
     for u in daily:
      t=sunday(u-h)
      if t-30<=x<=t-3 and day(created)<t:reserved.add((i,t,h))
 blocked=used|old|set(d['harvest'])|supplement_guard(d)|set(d['ambiguous'])
 return blocked,reserved
def potential(d,good,checked):
 asof=day(d['as_of'][:10])
 block,reserve=exclusions(d)
 allpairs=windows(good,asof)
 old={(i,t,h) for i,t,h,v,g in allpairs}
 primary=d['point_hash']['primary']
 per=by_day(good)
 by_date=defaultdict(list)
 repeats=defaultdict(set)
 for key,lakes in checked.items():repeats[passkey(key)].update(lakes)
 stats=Counter()
 for key,(dat,created,v,c,bbox) in d['catalogue'].items():
  date=day(dat);ready=max(day(created)+1,date+3)
  if key in block or v not in ('NT_003','NT_004') or not FIRST<=date<=asof-3 or ready>asof or bbox[2]-bbox[0]>85:continue
  by_date[date,v].append((key,bbox,ready))
  stats['not_reserved']+=1
 scene_opts=defaultdict(dict)
 places={}
 for (i,v,g),m in sorted(per.items()):
  if primary.get(i)!=g:continue
  pts=d['point_grids'][g]
  if len(pts)<3:continue
  b,geo,country=group(d,i,g)
  places[i]=(b,geo,country)
  allowed=defaultdict(list)
  # A known input defines several possible target windows, a known target exactly one issue per lead.
  for h in LEADS:
   ts=set()
   for x in m:
    ts.add(sunday(x-h))
    ts.update(range(sunday(x+3+6),x+31,7))
   for t in sorted(ts):
    if t<FIRST or t+h+6+3>asof or (i,t,h) in old or (i,t,h) in reserve:continue
    inputs=[o for x in sorted(m) if t-30<=x<=t-3 and (o:=choose(m[x],t))]
    targets=[o for x in sorted(m) if t+h<=x<=t+h+6 and (o:=choose(m[x],asof))]
    if bool(inputs)==bool(targets):continue
    role='target' if inputs else 'input'
    anchor=inputs[-1] if inputs else targets[0]
    low,high=(t+h,t+h+6) if inputs else (max(FIRST,t-30),t-3)
    for date in range(low,high+1):
     if date in m or (date,v) not in by_date:continue
     allowed[date].append((t,h,role,anchor))
  for date,windows_ in allowed.items():
   for key,(w,s,e,n),ready in by_date[date,v]:
    x,y=pts[0]
    if not w-6<=x<=e+6 or not s-6<=y<=n+6:continue
    count=sum(w<=x<=e and s<=y<=n for x,y in pts)
    if count<max(3,len(pts)*.25):continue
    evidence='query' if i in d['queries'][key] else ('repeat' if i in repeats[passkey(key)] else 'bbox')
    for t,h,role,anchor in windows_:
     if role=='input' and ready>t:continue
     benefit=(i,t,h)
     scene_opts[key][benefit]=dict(hydrolakes=i,country=country,tile=b,held=geo,split=partition(t,h,geo),issue=iso(t),lead=h,
       missing=role,processing=v,request_date=iso(date),candidate_scene=key,anchor=iso(anchor.date),anchor_scene=anchor.key,
       anchor_ready=iso(anchor.ready),input_from=iso(t-30),input_through=iso(t-3),target_from=iso(t+h),target_through=iso(t+h+6),
       scene_ready=iso(ready),spatial_support=evidence,bbox_points=count,grid_points=len(pts),grid_sha256=g)
 stats.update(dict(candidates=len(scene_opts),opportunities=sum(map(len,scene_opts.values())),unique_windows=len({x for a in scene_opts.values() for x in a})))
 return scene_opts,stats,allpairs
def coverage_budget(options,d,limit):
 """Maximise distinct usable rows at fixed budget. Quotas control geographic and 2025+ coverage."""
 import numpy as np,warnings
 from scipy.optimize import milp,Bounds,LinearConstraint
 from scipy.sparse import csr_matrix,eye,hstack
 keys=sorted(k for k,r in options.items() if any(v['split']!='excluded' for v in r.values()))
 units={k:r for scene in keys for k,r in options[scene].items() if r['split']!='excluded'}
 ix={u:j for j,u in enumerate(sorted(units))}
 n=len(keys);m=len(ix)
 if n<=limit:return set(keys),{'eligible_pool':m,'optimum':m,'geo_fraction':1,'time_fraction':1}
 cols=[];indices=[]
 for j,key in enumerate(keys):
  for u in options[key]:
   if u in ix:indices.append(ix[u]);cols.append(j)
 A=csr_matrix((np.ones(len(cols)),(indices,cols)),shape=(m,n))
 sets=[LinearConstraint(hstack([-A,eye(m)]),-np.inf,np.zeros(m)),
       LinearConstraint(np.r_[np.ones(n),np.zeros(m)],0,limit)]
 # One extra window outweighs all cloud/scene tie-breaks combined.
 penalty=[]
 for j,k in enumerate(keys):
  cloud=d['catalogue'][k][3]
  penalty.append((.01+(.5 if cloud is None else cloud/100)+j/n*.001)/(2*limit))
 c=np.r_[penalty,-np.ones(m)]
 for gf,tf in [(1.,.90),(.95,.85),(.90,.75),(0.,0.)]:
  rules=list(sets)
  for lab,frac in [('geo',gf),('time',tf)]:
   for h in LEADS:
    v=np.array([units[k]['split']==lab and k[2]==h for k in sorted(ix)],float)
    rules.append(LinearConstraint(np.r_[np.zeros(n),v],math.ceil(v.sum()*frac),np.inf))
  with warnings.catch_warnings():
   warnings.filterwarnings('ignore',message='Unrecognized options detected.*',category=RuntimeWarning)
   sol=milp(c,integrality=np.r_[np.ones(n),np.zeros(m)],bounds=Bounds(0,1),constraints=rules,
    options={'threads':1,'mip_rel_gap':0.,'time_limit':15.})
  if sol.status==2:continue
  if not sol.success:raise RuntimeError(sol.message)
  winners={k for k,x in zip(keys,sol.x[:n]) if x>.5}
  actual={u for k in winners for u in options[k] if u in ix}
  assert len(winners)<=limit and len(actual)==round(sum(sol.x[n:]))
  return winners,dict(eligible_pool=m,optimum=len(actual),geo_fraction=gf,time_fraction=tf)
 raise ValueError('No feasible scene selection')

def schedule(d,good,checked,limit=80):
 opts,stats,pairs=potential(d,good,checked)
 winners,opt=coverage_budget(opts,d,limit)
 stats.update(opt)
 opts={k:v for k,v in opts.items() if k in winners}
 used=set();covered=set()
 for i,t,h,v,g in pairs:
  b,geo,_=group(d,i,g)
  covered.add((b,h,partition(t,h,geo)))
 rows=[];plan=[];track=[];assigned=set()
 for rank in range(1,limit+1):
  best=None
  for key,options in opts.items():
   if key in used:continue
   extra={k:r for k,r in options.items() if k not in assigned}
   if not extra or all(r['split']=='excluded' for r in extra.values()):continue
   date,ready,v,cloud,rect=d['catalogue'][key]
   # Deterministic priorities, not probabilities. Score only marginal, complete, same-version opportunities.
   weight=0;blocks=set();spatial=0
   for (i,t,h),r in extra.items():
    b=(r['tile'],h,r['split'])
    spatial+=r['spatial_support']!='bbox'
    if b not in covered and r['split']!='excluded':blocks.add(b)
    weight+=(1+.45*(r['split']=='geo')+.3*(r['issue']>='2025')+.35*(r['spatial_support']!='bbox'))*(0 if r['split']=='excluded' else 1)
   discount=1-.65*(cloud if cloud is not None else 50)/100
   objective=((weight+.65*len(blocks))*discount,len(extra),spatial,key)
   if best is None or objective>best[0]:best=objective,key,extra,blocks
  if best is None:break
  objective,key,extra,blocks=best
  used.add(key);covered.update(blocks);assigned.update(extra)
  date,ready,v,cloud,rect=d['catalogue'][key]
  ids=sorted({i for i,t,h in extra},key=int)
  leads=' '.join(sorted({str(h) for i,t,h in extra}));roles=' '.join(sorted({r['missing'] for r in extra.values()}))
  rows.append(dict(zip(HEADER,[rank,key,date,v,cloud if cloud is not None else '',len(ids),len(extra),' '.join(ids),leads,roles])))
  for k,r in sorted(extra.items(),key=lambda x:(int(x[0][0]),x[0][1:])):
   plan.append(dict(rank=rank,**r))
  track.append(dict(rank=rank,new_windows=len(extra),new_blocks=len(blocks),geo_windows=sum(x['split']=='geo' for x in extra.values()),
   recent_windows=sum(x['issue']>='2025' for x in extra.values()),spatially_supported=objective[2],score=round(objective[0],4)))
 assert sum(r['split']!='excluded' for r in plan)==opt['optimum']
 stats.update(dict(selected_scenes=len(rows),selected_windows=len(plan),selected_lakes=len({x['hydrolakes']for x in plan})))
 return rows,plan,track,stats
if __name__=='__main__':
 d=read(snapshot(sys.argv[1]));good,_,_,_,checked=observations(d)
 rows,plan,track,stats=schedule(d,good,checked)
 print(stats,Counter((x['split'],x['lead']) for x in plan),Counter(x['issue'][:4] for x in plan))
 for r in rows[:5]:print(*r.values())
