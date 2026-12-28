"""Catalogue gaps only. These are search intervals, never evidence or scene IDs for fill_windows."""
import runpy
from pathlib import Path
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-check-v2.py'))).items() if not k.startswith('_')})
def run(tag,ver):
 d=read(snapshot(tag));asof=day(d['as_of'][:10]);good,_,_,_,_=observations(d)
 existing={(i,t,h)for i,t,h,v,g in windows(good,asof)}
 occupied={*existing}
 for f in ('AlgaDoc-OLCI-priority.csv','AlgaDoc-OLCI-priority-v2.csv'):
  occupied.update((r['hydrolakes'],day(r['issue']),int(r['lead']))for r in csv_in(HERE/f))
 # The anchor and a missing week may occur in either order. Exclude even catalogue-only windows.
 dates=defaultdict(list)
 for date,created,v,cloud,bbox in d['catalogue'].values():dates[day(date)].append(bbox)
 searchdates={day(last)-j for last in ('2026-12-27','2026-07-12','2025-04-24','2024-09-05','2023-06-27') for j in range(19)}
 requests=defaultdict(dict);why=Counter()
 for (i,v,g),days in by_day(good).items():
  if g!=d['point_hash']['primary'].get(i):continue
  pts=d['point_grids'][g];x,y=pts[len(pts)//2]
  b,held,country=group(d,i,g)
  @lru_cache(None)
  def already_covered(u):
   if u in searchdates:return True
   for w,s,e,n in dates[u]:
    if w-6<=x<=e+6 and s-6<=y<=n+6 and sum(w<=xx<=e and s<=yy<=n for xx,yy in pts)>=max(3,.25*len(pts)):return True
   return False
  for h in LEADS:
   possible={sunday(a-h)for a in days}
   for a in days:possible.update(range(sunday(a+9),a+31,7))
   for t in sorted(possible):
    key=i,t,h
    split=partition(t,h,held)
    if key in occupied or t<FIRST or t+h+9>asof or split=='excluded':continue
    known_x=[z for k in sorted(days) if t-30<=k<=t-3 and (z:=choose(days[k],t))]
    known_y=[z for k in sorted(days) if t+h<=k<=t+h+6 and (z:=choose(days[k],asof))]
    if bool(known_x)==bool(known_y):continue
    role='target' if known_x else 'input'
    anchor=known_x[-1] if known_x else known_y[0]
    starts=[t+h] if known_x else [t-9,t-16,t-23,t-30]
    for lo in starts:
     if lo<FIRST or any(already_covered(a)for a in range(lo,lo+7)):continue
     if known_y and any(u.date>lo+6 and u.ready<=t for k in days if k<t for u in days[k]):continue
     assert (known_x and t-30<=anchor.date<=t-3 and anchor.ready<=t) or (known_y and t+h<=anchor.date<=t+h+6)
     label=(split,b,v,anchor.key[:3],lo)
     requests[label][key]=dict(hydrolakes=i,country=country,issue=iso(t),lead=h,missing=role,
       input_from=iso(t-30),input_until=iso(t-3),target_from=iso(t+h),target_until=iso(t+h+6),anchor=iso(anchor.date),
       anchor_scene=anchor.key,grid_sha256=g,lon=x,lat=y)
     break
 batches=[];details=[];used=set();lakes=set();tiles=set()
 for k in range(1,81):
  best=None
  for key,options in requests.items():
   split,b,v,sat,lo=key
   if key in used:continue
   r=[row for (i,t,h),row in options.items()if (i,h,split) not in lakes]
   if not r:continue
   weight={'geo':2.5,'fit':1.5,'time':1.25,'dev':1}[split]
   score=(weight*(len(r)+int((split,b) not in tiles)+.2*(lo>=day('2025-01-01'))),len(r),key)
   if best is None or score>best[0]:best=score,key,r
  if not best:break
  _,key,rows=best
  split,b,v,sat,lo=key
  used.add(key);tiles.add((split,b))
  ids=sorted({r['hydrolakes'] for r in rows},key=int)
  common=dict(rank=k,split=split,tile=b,preferred_satellite=sat,processing_required=v,search_from=iso(lo),search_until=iso(lo+6))
  xs=[r['lon']for r in rows];ys=[r['lat']for r in rows]
  batches.append(dict(**common,possible_windows=len(rows),lakes=len(ids),hydrolakes=' '.join(ids),
   bbox_west=round(min(xs)-.0001,5),bbox_south=round(min(ys)-.0001,5),bbox_east=round(max(xs)+.0001,5),bbox_north=round(max(ys)+.0001,5)))
  for r in sorted(rows,key=lambda v:(int(v['hydrolakes']),v['lead'],v['issue'])):
   lakes.add((r['hydrolakes'],r['lead'],split))
   assert (r['hydrolakes'],day(r['issue']),r['lead']) not in occupied
   details.append(dict(**common,**r))
 assert len(details)==len({(r['hydrolakes'],r['issue'],r['lead']) for r in details})
 save_csv(fpath('catalogue-gaps',ver),batches)
 save_csv(fpath('catalogue-windows',ver),details)
 print(len(batches),len(details),len({r['hydrolakes']for r in details}),Counter(r['split'] for r in details))
if __name__=='__main__':run(safe(sys.argv[1]),safe(sys.argv[2]))
