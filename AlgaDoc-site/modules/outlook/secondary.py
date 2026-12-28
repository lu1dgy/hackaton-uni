"""Distinct operational GLCD250-MOD forecast without borrowing CCI units or a neighbouring series."""
import numpy as np
import math,zipfile
from functools import lru_cache
from .archive import DATA,day,iso
from .modelfeatures import NAMES,build,POWER
from .forecast import read
from .score import predict
from .prepare import held

@lru_cache(1)
def source():
    return zipfile.ZipFile(DATA/'AlgaDoc-GLCD.zip')

def look(i,when,windows,coords,power=None):
    key=str(i)
    if key not in read('GLCD-archive'):return None
    z=source()
    a=np.frombuffer(z.read(key),'<f4').reshape(3,-1).T.astype(float)
    a=a[a[:,0]<=when-3]
    if not len(a):return
    summary=dict(product='GLCD250-MOD',source_doi='10.5281/zenodo.22913019' if int(i)>2000 else '10.5281/zenodo.22912781',first=iso(a[0,0]),days=len(a),end=iso(a[-1,0]),windows=[])
    for w in windows:
        h=w['lead']
        calc=build(a,coords,[when],h,power)
        if not calc or not calc[1][0]:continue
        x,_,p80,count=calc
        f=dict(zip(NAMES,x[0]))
        validation=read('GLCD-validation')
        season=validation['season'+str(h)]
        baseline=float(f['recent_season_p'])
        comp=round(predict(read('GLCD-models')['season'+str(h)],f),5)
        wx=validation.get('power'+str(h),{})
        current=all(math.isfinite(f[t])for t in POWER)
        candidate=round(predict(read('GLCD-models')['power'+str(h)],f),5) if current and wx else None
        mode='power' if candidate is not None and wx.get('enabled') else 'season'
        report=(wx if mode=='power' else season).get('space_time')
        obj=dict(lead=h,mode=mode,product='GLCD250-MOD',reference_start=2002,
                 p80=round(p80,5),ref_days=int(count[0]),season_baseline=round(float(f['season_p']),5),
                 rolling_baseline=round(baseline,5),season_model=comp,spatial_holdout=held(*coords[:2]),
                 probability=candidate if mode=='power' else round(baseline,5),
                 method='GLCD + NASA POWER' if mode=='power' else 'rolling seasonal frequency')
        if report:
            r={k:v for k,v in report.items() if k not in ('reliability','lake_ci95')}
            if mode=='season':
                # The actual fallback is the regularized frequency. Name the alternative explicitly.
                r.update(brier=report['season_brier'],skill=0.0,auc=None,ap=None,
                         seasonal_model_brier=report['brier'])
            obj.update(validation=r,benchmark=r)
        if mode=='power':obj.update(input_date=iso(when-5),input_age=5)
        if candidate is not None:obj['power_trial']=dict(probability=candidate,enabled=bool(wx.get('enabled')))
        record=read('GLCD-updates').get(key,{}).get(str(h))
        if record and read('GLCD-history')['issued']==iso(when):
            if record['season']!=obj['rolling_baseline'] or record['p80']!=obj['p80']:
                raise RuntimeError('GLCD archive and dated comparison disagree')
            obj['archive_update']=record
        obj['primary']=w['status']!='ok'
        summary['windows'].append(obj.copy())
        if w['status']!='ok':
            w.update(obj,status='ok')
    return summary
