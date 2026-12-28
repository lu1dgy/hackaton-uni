"""Offline retrospective experiment. Does not read or write production forecasts."""
import csv
import gzip
import hashlib
import json
import platform
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import sklearn
from sklearn.ensemble import ExtraTreesRegressor
from sklearn.impute import SimpleImputer

HERE = Path(__file__).resolve().parent
P3 = HERE.parent / 'ml_ready' / 'results'
GROUPS = ['weather_only','lagged_biology_experimental','all_iolr_experimental']
SEED = 1414
TREES = 240
DELAY = timedelta(days=8)


def read(name):
    path = P3 / name
    with (gzip.open if name.endswith('.gz') else open)(path, 'rt', encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def load():
    q = json.loads((P3/'quality.json').read_text())
    if q['assumed_iolr_delay_days_after_end_of_sample_date'] != 7:
        raise ValueError('Expected P3 delay scenario')
    names = ['A_weather.csv.gz','A_iolr_lags.csv.gz','targets.csv','feature_allowlists.json']
    hashes = {}
    for name in names:
        raw = (P3/name).read_bytes()
        if not name.endswith('.gz'):
            raw = raw.replace(b'\r\n', b'\n')
        hashes[name] = hashlib.sha256(raw).hexdigest()
        if hashes[name] != q['outputs'][name]:
            raise ValueError('P3 checksum mismatch: '+name)
    w, bio, labels = map(read, names[:3])
    groups = json.loads((P3/names[3]).read_text())
    rows = []
    previous = None
    for a,b,c in zip(w,bio,labels,strict=True):
        d = date.fromisoformat(c['event_date'])
        target = date.fromisoformat(c['target_date'])
        if any(r['site_id']!='kinneret-tal-a' or r['event_date']!=str(d) for r in (a,b,c)):
            raise ValueError('Site or date mismatch')
        if target!=d+timedelta(days=7) or (previous and d<=previous):
            raise ValueError('Invalid chronology')
        previous = d
        if not c['target_t7'] or c['split']=='purged_boundary':
            continue
        fields = {**a,**b}
        x = {k:float(fields[k]) if fields[k] else np.nan for k in groups[GROUPS[-1]]}
        if any(k in c for k in x) or any(k.endswith('_lag_7d') for k in x):
            raise ValueError('Unsafe feature')
        rows.append((d,target,c['split'],float(c['target_t7']),x))
    return rows,groups,hashes


def partition(rows, stage):
    allowed = {'validation':{'train'},'historical_test':{'train','validation'}}[stage]
    test = [r for r in rows if r[2]==stage]
    first = date(2013 if stage=='validation' else 2017,1,1)
    train = [r for r in rows if r[2] in allowed and r[1]+DELAY<=first]
    if max(r[1]+DELAY for r in train)>min(r[0] for r in test):
        raise ValueError('Training labels not mature')
    return train,test


def estimate(train, test, groups):
    y = np.array([r[3] for r in train])
    month = {m:float(np.median([r[3] for r in train if r[1].month==m])) for m in range(1,13)}
    seasonal = np.array([month[r[1].month] for r in test])
    last = np.array([r[4]['microcystis_last'] for r in test])
    pred = {'season':seasonal, 'last_or_season':np.where(np.isnan(last),seasonal,last)}
    for group in GROUPS:
        def matrix(part):
            return np.array([[r[4][k] for k in groups[group]] for r in part])
        prep = SimpleImputer(strategy='median',add_indicator=True)
        x = prep.fit_transform(matrix(train))
        # Fixed hyperparameters. Median in each terminal node targets absolute loss.
        model = ExtraTreesRegressor(n_estimators=TREES, criterion='absolute_error',
            min_samples_leaf=6,max_features=0.65,max_depth=9,random_state=SEED,n_jobs=2)
        model.fit(x,y)
        pred[group] = model.predict(prep.transform(matrix(test)))
    return pred


def metrics(truth, p):
    return {'mae':float(np.mean(abs(truth-p))), 'rmse':float(np.sqrt(np.mean((truth-p)**2)))}


def run(dest=HERE):
    rows,groups,hashes = load()
    summary = dict(input_sha256=hashes,python=platform.python_version(),numpy=np.__version__,
                   sklearn=sklearn.__version__,site='kinneret-tal-a',lake_id=1414,
                   mode='retrospective_only',live_prediction=None,seed=SEED,trees=TREES)
    outputs = []
    reference,_=partition(rows,'validation')
    threshold=float(np.quantile([r[3] for r in reference],0.90))
    summary['exploratory_train_p90']=threshold
    for stage in ('validation','historical_test'):
        train,test = partition(rows,stage)
        predictions = estimate(train,test,groups)
        y = np.array([r[3] for r in test])
        scores = {key:metrics(y,p) for key,p in predictions.items()}
        if stage=='validation':
            selected = min(GROUPS,key=lambda k:scores[k]['mae'])
            summary['validation_choice'] = selected
        summary[stage] = dict(fit_n=len(train),last_train_target=str(train[-1][1]),
            first_cutoff=str(test[0][0]),n=len(test),scores=scores,
            persistence_fallback=sum(int(np.isnan(r[4]['microcystis_last'])) for r in test))
        high = y>threshold
        alerts = predictions[selected]>threshold
        summary[stage]['exploratory_peaks'] = dict(actual=int(high.sum()),flagged=int(alerts.sum()),
            hits=int((high & alerts).sum()),misses=int((high & ~alerts).sum()),
            largest_target=str(test[int(y.argmax())][1]),observed_max=float(y.max()),
            predicted_at_max=float(predictions[selected][y.argmax()]))
        if stage=='historical_test':
            years=np.array([r[0].year for r in test])
            summary['years']={str(year):dict(n=int(sum(years==year)),scores={
                k:metrics(y[years==year],p[years==year]) for k,p in predictions.items()})
                for year in sorted(set(years))}
        for i,r in enumerate(test):
            outputs.append(dict(split=stage,cutoff=str(r[0]),target_date=str(r[1]),observed=r[3],
                                **{k:round(float(v[i]),9) for k,v in predictions.items()}))
    dest.mkdir(exist_ok=True,parents=True)
    (dest/'metrics.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n')
    with (dest/'predictions.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(outputs[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(outputs)
    return summary


if __name__=='__main__':
    result=run()
    print(result['validation_choice'])
    for stage in ('validation','historical_test'):
        print(stage,result[stage])
