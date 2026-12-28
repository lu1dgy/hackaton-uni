"""Fit local level corrections and replay frozen AlgaDoc modes on subsequent weeks.

No source/track pooling. No gap filling. The after-2022 Sentinel-3 publication
does not enter the historical labels or the 2017–20 fit.
"""
from collections import Counter
import gzip
import hashlib
import io
import json
import sys
import zipfile

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score

from . import anomalies, features, level_series, power, updated
from .archive import DATA, day, iso, load
from .forecast import archive, read
from .level_effect import CCI, GLCD, DELAY, FILE, sample, adjusted
from .secondary import source
from .train_enso import seasonal

SPLIT = day('2021-01-01')
STOP = {CCI: day('2023-01-01'), GLCD: day('2025-01-01')}
GAP = {CCI:1458, GLCD:727}
RIDGE = 16.
INPUT = DATA.parent/'reference/AlgaDoc-OLCI-level-inputs.json.gz'
OUT = DATA/'AlgaDoc-level-test.json'


def save_zipped(path, obj):
    raw=json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(',',':'),sort_keys=True).encode()
    temp=path.with_suffix('.tmp')
    temp.write_bytes(gzip.compress(raw,mtime=0))
    temp.replace(path)


def snapshot():
    from .fresh import olci
    records = olci()[0]
    ready = {}
    for key in level_series.keys():
        if key not in records:
            continue
        rows = [[iso(d),*rest] for d,*rest in records[key] if SPLIT-30<=d<STOP[CCI]]
        if rows:
            ready[key]=rows
    if '1414' not in ready:
        raise RuntimeError('Missing historical OLCI scenes')
    save_zipped(INPUT,ready)


def fit(levels, p, y):
    """Penalised logistic update to a fixed seasonal offset."""
    centre, sd = levels.mean(axis=0), levels.std(axis=0)
    if np.min(sd)<1e-6:
        return
    x = (levels-centre)/sd
    w = np.zeros(2)
    for _ in range(60):
        q = p/(p+(1-p)*np.exp(np.clip(-x@w,-40,40)))
        hess = x.T@((q*(1-q))[:,None]*x)+RIDGE*np.eye(2)
        step = np.linalg.solve(hess,x.T@(q-y)+RIDGE*w)
        w -= step
        if abs(step).max()<1e-9:
            break
    else:
        raise ValueError('Nonconvergent level fit')
    return dict(means=centre.tolist(), scales=sd.tolist(), weights=w.tolist(),
                ranges=np.array([levels.min(axis=0),levels.max(axis=0)]).T.tolist(),
                train_weeks=len(y),train_events=int(y.sum()), validation={})


def score(rows, mode):
    y,p,q,season=np.array([[r['event'],r[mode],r[mode+'_level'],r['season']] for r in rows]).T
    old,new,ref = ((v-y)**2 for v in (p,q,season))
    mixed = len(np.unique(y))>1
    auc=lambda v:round(float(roc_auc_score(y,v)),6) if mixed else None
    by_year = {}
    for year in sorted({r['issued'][:4] for r in rows}):
        sel = np.array([r['issued'][:4]==year for r in rows])
        by_year[year]=dict(weeks=int(sel.sum()),events=int(y[sel].sum()),
                          baseline_brier=round(float(old[sel].mean()),8), brier=round(float(new[sel].mean()),8))
    # At least two full test periods, no loss of ordering, improvement in most years.
    passed = bool(len(y)>=40 and min(y.sum(),len(y)-y.sum())>=8 and len(by_year)>=2
                  and min(v['weeks'] for v in by_year.values())>=10
                  and sum(v['brier']<v['baseline_brier'] for v in by_year.values())>len(by_year)/2
                  and new.mean()<min(old.mean(),ref.mean()) and auc(q)>=auc(p))
    return dict(weeks=len(rows), events=int(y.sum()), baseline_brier=round(float(old.mean()),8),
                brier=round(float(new.mean()),8), season_brier=round(float(ref.mean()),8),
                skill=round(float(1-new.mean()/ref.mean()),6) if ref.mean() else None,
                baseline_auc=auc(p),auc=auc(q),ap=round(float(average_precision_score(y,q)),6) if mixed else None,
                mean_before=round(float(p.mean()),6), mean_after=round(float(q.mean()),6),
                years=by_year, passed=passed)


def optical_base(key, water, rows, issue, h):
    record = updated.current('olci',issue,{'tail':rows})
    if not record:
        return None
    history = water[water[:,0]<=max(features.START-1,issue-GAP[CCI])]
    result = features.build(history,read('lakes')[key],[issue],h)
    if not result or not result[1][0]:
        return None
    f = dict(zip(features.NAMES,result[0][0]))
    spec=read('transfer')[str(h)]['olci']
    if not spec['enabled']:
        return None
    x=updated.vector('olci',f,issue-day(record[0]),record[3],record[4],record[6])
    return round(updated.infer(spec,x),5),record[0],round(f['recent_season_rate'],5)


def train(key, product, h, water, obs, power_data):
    ref = water[water[:,0]<features.START]
    if len(ref)<60 or np.ptp(ref[:,0])<730:
        return None,[]
    p50,p80 = np.percentile(ref[:,1],[50,80])
    if p50>=p80 or p80<=0:
        return None,[]
    meta = level_series.info(key)
    readings = level_series.series(key)
    # Original lag_trial weekly grid, with no training target crossing into 2021.
    d=np.arange(features.START,STOP[product]-h-6,7)
    keep=(d+h+6+DELAY<SPLIT)|(d>=SPLIT)
    d=d[keep]
    median,n=features.bounds(water,d,h)
    season,ok=seasonal(water,p80,d+h,h,product,cutoff_days=GAP[product])
    rows=[]
    for j in np.flatnonzero((n>=2)&ok):
        record=sample(readings,meta['period_days'],d[j])
        if record['complete'] and d[j]-day(record['through'])<=30:
            rows.append((j,record))
    fit_rows=[(j,r) for j,r in rows if d[j]<SPLIT]
    if len(fit_rows)<40 or len({iso(d[j])[:4] for j,_ in fit_rows})<2:
        return None,[]
    y=np.array([median[j]>p80 for j,_ in fit_rows],float)
    if min(y.sum(),len(y)-y.sum())<6:
        return None,[]
    model=fit(np.array([[r['level_m'],r['change_m']] for j,r in fit_rows]),
              np.array([season[j] for j,_ in fit_rows]),y)
    if model is None:
        return None,[]
    model['p80']=round(float(p80),5)
    test=[]
    wx = read('anomalies').get('glcd'+str(h),{}) if product==GLCD else {}
    if power_data is not None and wx.get('enabled'):
        meta_power,a=power_data
        met=anomalies.contrasts(a,day(meta_power['start']),d)
    else:
        met=None
    for j,r in rows:
        issue=int(d[j])
        if issue<SPLIT:
            continue
        base=float(season[j])
        item=dict(issued=iso(issue),target=iso(issue+h),days=int(n[j]),event=int(median[j]>p80),
                  level_m=round(r['level_m'],5),change_m=round(r['change_m'],5),through=r['through'],
                  in_range=all(lo<=value<=hi for (lo,hi),value in zip(model['ranges'],(r['level_m'],r['change_m']))),
                  season=base,season_level=adjusted(base,r,model))
        if product==CCI and obs:
            b=optical_base(key,water,obs,issue,h)
            if b:
                p,scene,benchmark=b
                assert abs(benchmark-base)<=1.01e-5
                item.update(olci=p,scene=scene,olci_level=adjusted(p,r,model))
        if met is not None and np.isfinite(met[j]).all():
            p=round(anomalies.probability(base,met[j],wx['weights']),5)
            item.update(atmosphere=p,atmosphere_level=adjusted(p,r,model))
        test.append(item)
    for mode in ('season','olci','atmosphere'):
        eligible=[r for r in test if mode in r and r['in_range']]
        if eligible:
            model['validation'][mode]=score(eligible,mode)
            if mode=='olci':
                scenes=len({r['scene'] for r in eligible})
                model['validation'][mode]['scenes']=scenes
                if scenes<12:
                    model['validation'][mode]['passed']=False
    return model,test


def run():
    if '--refresh-inputs' in sys.argv:
        snapshot()
    observations=json.loads(gzip.decompress(INPUT.read_bytes()))
    models={}
    totals=Counter()
    detail={}
    examples={}
    with zipfile.ZipFile(DATA/'AlgaDoc-POWER.zip') as z:
        for key in level_series.keys():
            meta=level_series.info(key)
            entry=dict(track=meta['track'],datum=meta['datum'])
            for product in (CCI,GLCD):
                if product==CCI:
                    a=load(archive(),key)
                elif key in source().NameToInfo:
                    a=np.frombuffer(source().read(key),'<f4').reshape(3,-1).T.astype(float)
                    a=a[a[:,0]>=day('2002-01-01')]
                else:
                    continue
                wx=power.station(io.BytesIO(z.read(key+'.npz'))) if product==GLCD and key+'.npz' in z.NameToInfo else None
                for h in features.HORIZONS:
                    spec,rows=train(key,product,h,a,observations.get(key),wx)
                    if not spec:
                        continue
                    entry.setdefault(product,{})[str(h)]=spec
                    totals[f'{product}_{h}_models']+=1
                    for mode,report in spec['validation'].items():
                        totals[f'{product}_{h}_{mode}_tested']+=1
                        totals[f'{product}_{h}_{mode}_passed']+=int(report['passed'])
                        label=f'{product}_{h}_{mode}'
                        detail.setdefault(label,[]).extend(r for r in rows if mode in r and r['in_range'])
                    if key=='1414':
                        examples.setdefault(product,{})[str(h)]=dict(model=spec,rows=rows)
            if CCI in entry or GLCD in entry:
                models[key]=entry
    versions={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in
              (INPUT,level_series.FILE,DATA/'AlgaDoc-water.zip',DATA/'AlgaDoc-GLCD.zip',
               DATA/'AlgaDoc-transfer.json',DATA/'AlgaDoc-anomalies.json')}
    summary=dict(sources=versions,series=len(level_series.keys()),lakes_with_fits=len(models),
                 train='2017–2020',test_end={k:iso(v-1) for k,v in STOP.items()},gap=GAP,
                 target_days=2,delay=DELAY,shift=28,counts=totals,kinneret=examples,pooled={})
    for label,rows in detail.items():
        result=score(rows,label.split('_')[-1])
        result.pop('passed')
        summary['pooled'][label]=result
    save_zipped(FILE,dict(schema=1,models=models))
    OUT.write_text(json.dumps(summary,indent=1,allow_nan=False,ensure_ascii=False)+'\n')
    print(len(models),dict(totals))


if __name__=='__main__':
    run()
