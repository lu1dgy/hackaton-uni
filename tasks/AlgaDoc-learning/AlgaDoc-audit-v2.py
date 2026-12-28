"""Incremental, offline audit of OLCI window availability and v1 queue recovery."""
import runpy
from pathlib import Path
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-windows-v2.py'))).items() if not k.startswith('_')})
def path(name,suffix='csv',where=HERE):
 return where/('AlgaDoc-OLCI-'+name+'.'+suffix)
def legacy_part(t,h,held):
 if not held and t+h+6<day('2023-07-01'):return 'fit'
 if not held and t>=day('2023-08-01') and t+h+6<day('2024-01-01'):return 'dev'
 if day('2024-02-02')<=t and t+h+6<day('2025-01-01'):return 'geo' if held else 'time'
 return 'excluded'
def shortage(rows):
 out=[]
 for scheme in ('new','v1_dates'):
  for h in LEADS:
   for phase in ('fit','dev','time','geo'):
    a=[r for r in rows if r['lead']==h and (r['split'] if scheme=='new' else legacy_part(day(r['issue']),h,r['held']))==phase]
    s=brief(a); n=250 if phase=='fit' else 100
    out.append(dict(calendar=scheme,lead=h,split=phase,minimum_rows=n,available_pairs=len(a),row_deficit=max(0,n-len(a)),
      lakes=s['lakes'],lake_deficit=max(0,20-s['lakes']),tiles=len({r['tile'] for r in a}),issue_dates=s['issue_dates'],
      distinct_input_lake_days=s['lake_inputs'],input_deficit=max(0,60-s['lake_inputs'])if phase!='fit' else '',
      multi_day=s['multiday'],prior_seasonal_3=s['seasonal3'],strict_seasonal=s['seasonal_strict'],
      matched_pair_deficit=max(0,n-s['seasonal_strict']),eligible_local_p80=0))
 return out
def recover(d,good,pairs):
 asof=day(d['as_of'][:10]);old={r['scene'] for r in d['previous']}
 from_job={o['scene'] for o in d['rows'].values() if o.get('priority')=='paired future window'}
 def absent(keys):return set(windows([x for x in good if x.key not in keys],asof))
 before=absent(old);before_fill=absent(from_job)
 rows=[];recovery=[];seen=set()
 def memberships(k,tup):
  x,y,_,_=tup
  return k==x.key or k in {z.key for z in y}
 for f in d['previous']:
  k=f['scene']
  o=[x for path,x in d['rows'].items() if x['scene']==k and path.startswith('observations/')]
  sup=[x for path,x in d['rows'].items() if x['scene']==k and path.startswith('supplement/')]
  status='fill_windows' if k in from_job else 'already_observed' if o else 'supplement_only' if sup else 'pending_or_unavailable'
  used={idx for idx,detail in pairs.items() if memberships(k,detail)}
  achieved=used-before
  additions=achieved-seen;seen.update(achieved)
  for r in d['requests']:
   if r['candidate_scene']!=k:continue
   i=r['hydrolakes'];t=day(r['issue']);h=int(r['lead'])
   matching=[pair for (j,u,l,v,g),pair in pairs.items() if (i,t,h,r['processing'])==(j,u,l,v)]
   assert len(matching)<=1
   resolved=any((p[0].key==k if r['missing']=='input' else k in {z.key for z in p[1]}) for p in matching)
   state=('exact_scene' if resolved else 'other_scene' if matching else 'not_observed' if not o and not sup else
       'quality_or_metadata' if any(i in obj['values'] for obj in o+sup) else
       'checked_no_valid_value' if any(i in obj['checked'] for obj in o+sup) else 'not_in_swath_or_grid')
   recovery.append(dict(rank=f['rank'],scene=k,hydrolakes=i,issue=r['issue'],lead=h,missing=r['missing'],status=state))
  vals=[x for x in recovery if x['scene']==k]
  rows.append(dict(rank=f['rank'],scene=k,date=f['date'],source=status,planned=len(vals),
   exact=sum(x['status']=='exact_scene' for x in vals),closed_elsewhere=sum(x['status']=='other_scene' for x in vals),
   observed_ids=len({i for obj in o+sup for i in obj['values']}),accepted_ids=len({x.i for x in good if x.key==k}),
   used_windows=len(used),new_vs_no_53=len(achieved),unique_credit=len(additions),positive_input_count=sum(pairs[idx][0].key==k for idx in used),
   positive_target_count=sum(k in {v.key for v in pairs[idx][1]} for idx in used)))
 assert seen==set(pairs)-before and len(recovery)==289
 summary=dict(states=Counter(r['source'] for r in rows),requests=Counter(r['status']for r in recovery),
  contributing_scenes=sum(r['used_windows']>0 for r in rows),contributing_exact=sum(r['exact']>0 for r in rows),
  new_lakes_vs_no_53=len({p[0] for p in pairs}-{p[0] for p in before}),new_windows_vs_no_53=len(set(pairs)-before),
  new_vs_no_fill_job=len(set(pairs)-before_fill),windows_without_53=len(before),
  new_by_lead={str(h):sum(k[2]==h for k in set(pairs)-before) for h in LEADS},new_by_role=Counter(r['missing'] for r in recovery if r['status']=='exact_scene'))
 return summary,rows,recovery
def geometry(d,pairs):
 import shapely,numpy as np
 out=[]
 for i,g in sorted({(k[0],k[-1]) for k in pairs},key=lambda k:int(k[0])):
  points=d['point_grids'][g];x,y=np.array(points).T
  assert sha(pack(points))==g and len(set(map(tuple,points)))==len(points)
  if i not in d['shore']:raise ValueError('No local polygon for '+i)
  source,rings=d['shore'][i]
  valid=np.zeros(len(x),bool)
  for r in rings:
   if len(r)<4:continue
   shape=shapely.Polygon(r)
   if not shape.is_valid:shape=shape.buffer(0)
   valid^=shapely.contains_xy(shape,x,y)
  assert valid.all(),(i,source,int(valid.sum()),len(x))
  out.append(dict(hydrolakes=i,grid_sha256=g,polygon_sha256=sha(pack(rings)),shore=source,points=len(x),inside=int(valid.sum()),
   count_sources=' '.join(sorted(k for k,v in d['point_hash'].items() if v.get(i)==g))))
 return out
def delta(previous,current):
 old=read(snapshot(previous));prev=windows(observations(old)[0],day(old['as_of'][:10]))
 def salient(rec):
  x,y,_,_=rec
  return [(v.key,v.source,v.chl,v.n,v.total) for v in [x,*y]]
 change=[]
 for key in sorted(set(prev)|set(current)):
  if key not in current:action='removed'
  elif key not in prev:action='added'
  elif salient(prev[key])!=salient(current[key]):action='updated'
  else:continue
  i,t,h,v,g=key
  def scenes(r):return ' '.join(q[0] for q in salient(r[key])) if key in r else ''
  change.append(dict(hydrolakes=i,issue=iso(t),lead=h,processing=v,grid_sha256=g,action=action,previous=scenes(prev),latest=scenes(current)))
 return change
def run(tag,previous='warmup-v2',name='v2',where=HERE):
 d=read(snapshot(tag)); asof=day(d['as_of'][:10])
 good,nominal,counts,bad,checked=observations(d)
 pairs=windows(good,asof);rows=pairrows(d,pairs)
 assert len({(p[0],p[1],p[2]) for p in pairs})==len(pairs)
 geometry_rows=geometry(d,pairs)
 summary,scenes,requested=recover(d,good,pairs)
 raw=windows(nominal,asof)
 changes=delta(previous,pairs)
 by_lake=[];known={o.i for o in nominal}
 for i in sorted(known,key=int):
  a=[x for x in good if x.i==i]
  groupinfo=group(d,i,a[0].grid) if a else ('','','')
  by_lake.append(dict(hydrolakes=i,country=groupinfo[2],tile=groupinfo[0],held=groupinfo[1],
   raw_qc_days=len({o.date for o in nominal if o.i==i}),accepted_days=len({o.date for o in a}),
   first=min([iso(o.date) for o in a],default=''),last=max([iso(o.date) for o in a],default=''),
   supplement_days=len({o.date for o in a if o.source=='supplement'}),
   pairs14=sum(r['hydrolakes']==i and r['lead']==14 for r in rows),pairs30=sum(r['hydrolakes']==i and r['lead']==30 for r in rows)))
 partitions=shortage(rows)
 covered=Counter((p['issue'][:4],p['lead'],p['tile']) for p in rows)
 summary_data=dict(as_of=d['as_of'],snapshot=tag,sha256=sha(snapshot(tag).read_bytes()),prior_snapshot=previous,
   inputs=dict(catalogue=len(d['catalogue']),observations=sum(k.startswith('observations/') for k in d['rows']),
   supplement=sum(k.startswith('supplement/') for k in d['rows']),files=len(d['rows']),scenes=len({o['scene'] for o in d['rows'].values()}),
   point_version=Counter(o.get('point_version') for o in d['rows'].values()),
   retained_legacy={k:len(v['hashes']) for k,v in d.get('legacy',{}).items()}),
   overall=brief(rows),by_lead={str(h):brief([r for r in rows if r['lead']==h]) for h in LEADS},
   independent_dates=len({(x.i,x.date) for x in good}),qc_lakes=len(known),eligible_lakes=len({x.i for x in good}),flags=counts,
   eligible_supplement_lake_days=len({(x.i,x.date) for x in good if x.source=='supplement'}),
   supplement_only_lake_days=len({(x.i,x.date) for x in good if x.source=='supplement'}-{(x.i,x.date) for x in good if x.source=='observations'}),
   without_metadata_screen=len(raw),geometry_points=sum(r['points']for r in geometry_rows),geometry_lakes=len(geometry_rows),
   countries=Counter(x['country'] for x in by_lake if x['pairs14'] or x['pairs30']),
   first_queue=summary,delta=Counter(c['action'] for c in changes),
   same_platform=sum(all(z.key[:3]==x.key[:3] for z in y) for x,y,_,_ in pairs.values()),
   first_input=min(r['input_date']for r in rows),last_target=max(r['target_dates'].split()[-1]for r in rows),
   strict_test=False,reason='No same-product 2002–2016 reference and inadequate matched seasonal support, train and holdout sizes.')
 for title,data in [('pairs',rows),('geometry',geometry_rows),('recovery',scenes),('requests',requested),('coverage',by_lake),('deficits',partitions)]:
  save_csv(path(title+'-'+name,where=where),data)
 save_csv(path('excluded-'+name,where=where),bad,['hydrolakes','date','scene','reason','source','point_version'])
 save_csv(path('delta-'+name,where=where),changes,'hydrolakes issue lead processing grid_sha256 action previous latest'.split())
 save_json(path('audit-'+name,'json',where),summary_data)
 print(json.dumps(summary_data,ensure_ascii=False))
if __name__=='__main__':run(*[safe(t)for t in sys.argv[1:]])
