"""Sensitivity analysis on a fixed spacecraft. Never choose the input from future target availability."""
import runpy
from pathlib import Path
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-check-v2.py'))).items() if not k.startswith('_')})
def run(tag,v):
 d=read(snapshot(tag));good=observations(d)[0];now=day(d['as_of'][:10])
 allpairs=windows(good,now);strict={};alternatives={};counts={}
 for sensor in ('S3A','S3B'):
  obs=[x for x in good if x.key.startswith(sensor)]
  one=windows(obs,now)
  # Distinct chains are diagnostic only. The same lake/issue can appear in both.
  assert set(one)<=set(allpairs)
  counts[sensor]={}
  for h in LEADS:
   rows=[r for r in pairrows(d,one) if r['lead']==h]
   counts[sensor][str(h)]=brief(rows)
  for key,detail in one.items():
   x,y,past,seasonal=detail
   assert all(a.key[:3]==sensor and a.ver==x.ver and a.grid==x.grid for a in [*y,*past])
   alternatives[sensor,key]=detail
   # Require exactly the input selected before observing any future satellite.
   if allpairs[key][0]==x:
    assert key not in strict
    strict[key]=detail
 rows=pairrows(d,strict)
 for r in rows:
  candidates=[x for x in good if x.i==r['hydrolakes'] and x.ver==r['processing'] and x.grid==r['grid_sha256'] and x.ready<=day(r['issue']) and x.date>=day(r['issue'])-30]
  x=min(candidates,key=lambda o:(-o.date,-o.n,o.key,o.source))
  assert x.key==r['input_scene'] and all(k[:3]==x.key[:3] for k in r['target_scenes'].split())
 def summary(h):
  u=[r for r in rows if r['lead']==h]
  return dict(size=brief(u),support={k:brief([r for r in u if r['split']==k]) for k in ['fit','dev','time','geo']})
 data=dict(as_of=d['as_of'],strict_selected={h:summary(h)for h in LEADS},fixed_spaceships=counts,
  combined_size=brief(rows),separate_series_rows=len(alternatives),separate_series_unique_keys=len({k for _,k in alternatives}))
 save_csv(fpath('single-platform',v),rows);save_json(fpath('platform',v,ext='json'),data)
 print(data['combined_size'],[(h,data['strict_selected'][h]['size']['windows'])for h in LEADS])
if __name__=='__main__':run(safe(sys.argv[1]),safe(sys.argv[2]))
