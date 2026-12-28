"""Check paired post-2022 GLCD days independently against the published measurements."""
import sys,os,json,gzip,csv,zipfile,hashlib
from pathlib import Path
from collections import Counter
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[1]))
sys.dont_write_bytecode=True
import numpy as np
from modules.outlook.archive import day,iso,DATA
from modules.outlook.prepare import held
from modules.outlook.modelfeatures import build,NAMES
from modules.outlook.features import bounds
import runpy
source=runpy.run_path(str(here/'AlgaDoc-source.py'))
snapshot=source['check']()
manifest=json.loads(snapshot.read('zenMOD2'))
assert manifest['id']==22912781 and manifest['metadata']['publication_date']=='2026-10-02'
meta=source['get_meta'](snapshot)
out=here/'AlgaDoc-sample.csv'
tmp=Path(os.environ['TMPDIR'])/out.name
with snapshot,source['get_zip'](snapshot,'GLCD') as z,source['get_zip'](snapshot,'measurements') as meas,tmp.open('w',newline='') as f:
 w=csv.writer(f)
 w.writerow(['hydrolakes','country','tile_holdout','issue','lead','input_date','input_mean_mg_m3','target_start','target_end','days','median_mg_m3','p80_mg_m3','exceeded','rolling_p','release','asof_available'])
 rows=[]
 for i in sorted(z.namelist(),key=int):
  if i not in {str(x) for x in (201,203,214,1401,1414,1432,1460,1703,1821,1971)}: continue
  a=np.frombuffer(z.read(i),'<f4').reshape(3,-1).T.astype(float)
  assert np.all(np.diff(a[:,0])>0) and np.isfinite(a).all()
  b=json.loads(meas.read('glcd/'+i))
  lookup={day(r[0]):float(np.float32(r[3])) for r in b}
  assert {int(d):v for d,v,_ in a if d>=day('2023-01-01')}==lookup
  for h in [14,30]:
   t=np.arange(day('2023-02-05'),day('2024-01-01')-h-6,7)
   y,n=bounds(a,t,h)
   built=build(a,meta[i],t,h)
   if not built:continue
   X,valid,p80,_=built
   for j in np.where(valid&(n>=2)&np.isfinite(X[:,NAMES.index('last_ratio')]))[0][:4]:
    d=int(t[j]); prev=d-int(X[j,NAMES.index('optical_age')])
    u=[v for k,v in lookup.items() if d+h<=k<=d+h+6]
    assert prev==max(k for k in lookup if k<=d-3) and prev>=d-30
    assert len(u)==n[j] and np.median(u)==y[j] and np.isclose(lookup[prev],X[j,NAMES.index('last_ratio')]*p80)
    assert np.allclose(build(a[a[:,0]<=d-3],meta[i],[d],h)[0][0],X[j],equal_nan=True)
    w.writerow([i,meta[i][2],int(held(*meta[i][:2])),iso(d),h,iso(prev),lookup[prev],iso(d+h),iso(d+h+6),n[j],y[j],p80,int(y[j]>p80),X[j,NAMES.index('recent_season_p')],'2026-10-02',0])
    rows.append([i,meta[i][2],h,iso(d),iso(prev),iso(d+h+6)])
assert rows
tmp.replace(out)
print(len(rows),[len(set(x)) for x in zip(*rows)],sorted({r[1] for r in rows}),min(r[4] for r in rows),max(r[5] for r in rows),hashlib.sha256(out.read_bytes()).hexdigest())
