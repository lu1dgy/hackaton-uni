"""Audit available OLCI windows and rank missing dates, without any external queries."""
import runpy
globals().update({k:v for k,v in runpy.run_path(str(__import__('pathlib').Path(__file__).with_name('AlgaDoc-source.py'))).items() if not k.startswith('_')})
from collections import defaultdict
import re,math
from modules.outlook.updated import eligibility
FIRST=day('2023-01-01')
CUT=day('2026-12-27')
END=CUT-3
def scene(row):
 u=row['assets']['chl-nn']['href']
 stamp=re.findall(r'\d{8}T\d{6}',u)
 assert len(stamp)==3
 version=u.split('.SEN3')[0][-3:]
 assert version.isdigit()
 return (day(row['properties']['datetime'][:10]),day(dt.date.fromisoformat(stamp[2][:8]).isoformat()),version)
def admissible(r):
 return bool(r[1]>=r[0]>=3 and r[0]>=.25*r[1] and .01<=r[2]<=300 and r[5]>0 and np.isfinite(r).all())
def pairs(dates,h):
 good=sorted(d for d in dates if FIRST<=d<=END)
 possible=[(x,y) for x in good for y in good if h+3<=y-x<=h+36 and min(x+30,y-h)>=max(x+3,y-h-6,FIRST) and max(x+3,y-h-6,FIRST)+h+6<=END]
 return len(possible)
def run():
 with check() as z,get_zip(z,'measurements') as m:
  cat={};scenes={}; ordered=defaultdict(list)
  for name in sorted(z.namelist()):
   if name.startswith('catalogue/'):
    for row in json.loads(gzip.decompress(z.read(name))):
     key=row['id']
     if key in cat:assert scene(cat[key])==scene(row)
     cat[key]=row
   if name.startswith('olci/'):
    o=json.loads(z.read(name))
    assert o['scene'] not in scenes
    scenes[o['scene']]=o
  meta=get_meta(z)
  published=defaultdict(dict)
  for key in m.namelist():
   if key.startswith('olci/'):
    i=key.split('/')[1]
    for r in json.loads(m.read(key)): published[i][day(r[0])]=r
  all_dates=defaultdict(dict);checked=defaultdict(set);lag=Counter()
  for key,o in scenes.items():
   d,created,v=scene(cat[key])
   assert iso(d)==o['date'] and created>=d and created<=CUT
   lag[created-d]+=1
   for i in o['checked']:checked[i].add(d)
   for i,r in o['values'].items():
    assert i in meta
    if r[1]>=r[0]>=max(3,.1*r[1]) and r[2]>0 and r[5]>0:
     if d not in all_dates[i] or all_dates[i][d][0][0]<r[0]:
      all_dates[i][d]=(r,v,max(d+3,created+1),key)
  pubraw=sum(map(len,published.values()))
  pubgood=sum(admissible(r[1:9]) for a in published.values() for r in a.values())
  assert all(set(a)<=set(all_dates[i]) for i,a in published.items())
  good={i:{d:o for d,o in a.items() if admissible(o[0])} for i,a in all_dates.items()}
  good={i:a for i,a in good.items() if a}
  for i,a in good.items():
   for d,(r,v,available,key) in a.items():
    assert eligibility('olci',available,[iso(d),*r])=='ok'
  for key,c in cat.items():
   d,ready,v=scene(c)
   if key in scenes or d<FIRST or ready>=CUT:continue
   x0,y0,x1,y1=c['bbox']
   if x1-x0>85:continue
   cloud=c['properties'].get('eo:cloud_cover')
   ordered[d,v].append((cloud if cloud is not None else 101,key,x0,y0,x1,y1))
  def candidates(i,lo,hi,v):
   lat,lon=meta[i][:2]
   # Bbox intersection is an opportunity, not a WQSF pass.
   return sorted((c,k,d) for d in range(lo,hi+1) for c,k,w,s,e,n in ordered[d,v] if w<=lon<=e and s<=lat<=n and d not in checked[i])
  counts=Counter();plans=[];coverage=[];by_key=defaultdict(set)
  for i in sorted(set(checked)|set(all_dates),key=int):
   a=good.get(i,{})
   if i not in meta:continue
   geo=held(*meta[i][:2]); block=tile(*meta[i][:2])
   dates=sorted(a)
   for h in [14,30]:
    cnt=Counter()
    grouped={}
    for d in dates:
     if d>END:continue
     r,v,ready,scene_id=a[d]
     # Known observation can anchor the input, or land in exactly one complete target week.
     for t in range(FIRST+max(0,(d-h-6-FIRST+6)//7)*7,min(d+30,END-h-6)+1,7):
      if not (t+h<=d<=t+h+6 or t-30<=d and ready<=t):continue
      grouped.setdefault((t,v),[[],[]])[int(t+h<=d<=t+h+6)].append(d)
    for (t,v),(inputs,targets) in grouped.items():
     if inputs and targets:
      cnt['paired']+=1
      continue
     if inputs:
      role='target';lo=t+h;hi=lo+6;anchor=max(inputs);quality=len(inputs)
      cnt['input_only']+=1
     else:
      role='input';lo=max(t-30,FIRST);hi=t-3;anchor=min(targets);quality=len(targets)
      cnt['target_only']+=1
      if hi<lo:continue
     options=candidates(i,lo,hi,v)
     if options:
      cloud,key,when=options[0]
      by_key[key,h,role].add(i)
     else:
      cloud,key=101,''
      when=next((d for d in (range(lo,hi+1) if role=='target' else range(hi,lo-1,-1)) if d not in checked[i]),None)
      if when is None:continue
     assert when not in a
     plans.append(dict(hydrolakes=i,country=meta[i][2],tile=block,held=int(geo),lead=h,missing=role,processing='NT_'+v,
       issue=iso(t),input_from=iso(max(t-30,FIRST)),input_through=iso(t-3),target_from=iso(t+h),target_through=iso(t+h+6),
       anchor=iso(anchor),anchor_count=quality,anchor_scene=a[anchor][3],request_date=iso(when),candidate_scene=key,
       cloud_pct=cloud if cloud<=100 else '',bbox_candidates=len(options),possible_ids=0))
    counts.update({str(h)+'_'+name:cnt[name] for name in ['input_only','target_only','paired']})
    coverage.append([i,meta[i][2],int(geo),len(checked[i]),len(all_dates[i]),len(a),iso(min(a)) if a else '',iso(max(a)) if a else '',h,cnt['input_only'],cnt['target_only'],cnt['paired']])
  # Rank interventions by local catalogue availability, number of other anchors served,
  # measured target support and scene cloud cover. Balance blocks, horizons and role.
  for p in plans:
   p['possible_ids']=len(by_key[p['candidate_scene'],p['lead'],p['missing']])
  def priority(p):
   return (not p['candidate_scene'], -p['possible_ids'],-min(p['anchor_count'],3),
     p['cloud_pct'] if p['cloud_pct']!='' else 101, -p['bbox_candidates'],int(p['hydrolakes']),p['issue'],p['request_date'])
  # One best window per ID/horizon/role, then rotate across tiles.
  chosen={};bins=defaultdict(list)
  for p in sorted(plans,key=priority):
   k=(p['hydrolakes'],p['lead'],p['missing'])
   if k in chosen:continue
   chosen[k]=p
   bins[p['tile'],p['lead'],p['missing']].append(p)
  queues=defaultdict(list)
  for b in bins.values():
   for j,p in enumerate(b):queues[p['lead'],p['missing']].append((j,p))
  ranked=[]
  for key in queues: queues[key].sort(key=lambda z:(not z[1]['candidate_scene'],z[0],priority(z[1])))
  for j in range(max(map(len,queues.values()))):
   for k in [(14,'target'),(30,'target'),(14,'input'),(30,'input')]:
    if j<len(queues[k]):ranked.append(queues[k][j][1])
  by_scene=defaultdict(list)
  for p in ranked:
   if p['candidate_scene']:by_scene[p['candidate_scene']].append(p)
  batches=[]
  for key,rr in by_scene.items():
   batch=rr[0]
   ids=sorted({p['hydrolakes'] for p in rr},key=int)
   batches.append([len(batches)+1,key,batch['request_date'],batch['processing'],batch['cloud_pct'],
    len(ids),len(rr),' '.join(ids),' '.join(sorted({str(p['lead']) for p in rr})), ' '.join(sorted({p['missing'] for p in rr}))])
  output('OLCI-scenes','rank scene date processing cloud_pct unique_ids windows hydrolakes leads roles'.split(),batches)
  header=list(ranked[0])
  output('OLCI-priority',['rank',*header],([i,*p.values()] for i,p in enumerate(ranked,1)))
  output('OLCI-coverage','hydrolakes country held checked_days raw_days quality_days first_good last_good lead input_only target_only pairs'.split(),coverage)
  gaps=Counter(y-x for a in good.values() for x in a for y in a if y>x)
  ready={i:{d:o for d,o in a.items() if o[2]<=CUT} for i,a in good.items()}
  summary=dict(asof=iso(CUT),through=iso(END),scenes=len(scenes),generated_after_days=lag,published_lakes=len(published),published_days=pubraw,published_qc=pubgood,
   cache_raw_days=sum(map(len,all_dates.values())),cache_raw_lakes=sum(bool(a) for a in all_dates.values()),quality_days=sum(map(len,good.values())),quality_lakes=len(good),
   quality_dates=len(set(d for a in good.values() for d in a)),after_delay_days=sum(map(len,ready.values())),after_delay_lakes=sum(bool(a) for a in ready.values()),
   max_per_id=max(map(len,good.values())),countries=sorted({meta[i][2] for i in good}),complete_windows=dict(counts),
   year_version=Counter(iso(d)[:4]+'_'+o[1] for a in good.values() for d,o in a.items()),
   any_issue_same_product={h:sum(pairs(a,h) for a in good.values()) for h in (14,30)},
   relaxed_without_25pct={h:sum(pairs(a,h) for a in all_dates.values()) for h in (14,30)},
   published_any_issue={h:sum(pairs([d for d,r in a.items() if admissible(r[1:9])],h) for a in published.values()) for h in (14,30)},
   observed_gap_lt_17_max=max(k for k in gaps if k<17),observed_gap_gt_15_min=min(k for k in gaps if k>15),
   backfill_count=len(ranked),backfill_lakes=len({r['hydrolakes'] for r in ranked}),
   with_unprocessed_scene=sum(bool(r['candidate_scene']) for r in ranked),distinct_candidate_scenes=len({r['candidate_scene'] for r in ranked if r['candidate_scene']}),
   local_candidates_by_role=Counter(str(r['lead'])+'_'+r['missing'] for r in ranked if r['candidate_scene']))
  save('OLCI-audit',summary)
  print(json.dumps({k:v for k,v in summary.items() if k!='countries'},indent=1))
if __name__=='__main__':run()
