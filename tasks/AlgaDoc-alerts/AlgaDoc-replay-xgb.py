"""Place next to the original AlgaDoc-hourly.py and run with Python 3.11+."""
import importlib.util
import json
from pathlib import Path
import numpy as np
import xgboost as xgb

root = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("hourly", root/"AlgaDoc-hourly.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)
a.T0 = a.T0.replace(year=2018)
a.N = a.hour(a.END)
params = dict(n_estimators=100, max_depth=3, learning_rate=.05, min_child_weight=5,
              reg_lambda=5, random_state=42, n_jobs=1, tree_method="hist")


def features(s, year, h, lag):
    r = a.table(s, year, h, lag)
    v, median80, median = s
    cut = r[:, 0].astype(int)-lag
    assert cut.min() >= 72
    z = np.clip((v[cut[:, None]-np.arange(73)]-median)/(median80-median), -5, 5)
    extra = []
    for w in (6, 12, 24, 48, 72):
        past = z[:, :w]
        avg = past.mean(1)
        extra.extend([z[:, 0]-z[:, w], avg, past.std(1), z[:, 0]-avg,
                      np.isfinite(past).mean(1)])
    return np.column_stack([r, *extra])


def fit(pool, info):
    original = a.train(pool, info)
    if 'models' not in original:
        return None
    dev = np.vstack([r[r[:, 1] == 0] for r in pool.values()])
    train = dev[dev[:, 2] >= 0]
    lr = original['models']['water']
    def logit(r):
        return a.expit(r[:, 4:18] @ lr['coefficients'] + lr['intercept'])
    model = xgb.XGBClassifier(**params).fit(train[:, 4:], train[:, 2])
    def trees(r):
        return model.predict_proba(r[:, 4:])[:, 1]
    return {name: (fn, np.quantile(fn(dev), [.90, .95]))
            for name, fn in [('lr', logit), ('xgb', trees)]}


def measure(y, called):
    hit, false, unknown = [int((called & (y == val)).sum()) for val in (1, 0, -1)]
    n = int((y == 1).sum())
    assert hit+false+unknown == called.sum()
    return dict(events=n, alerts=int(called.sum()), detected=hit, missed=n-hit,
                false_alerts=false, unverified=unknown, precision=a.rate(hit, hit+false),
                total_recall=a.rate(hit, n))


def group(stations, times, called, y):
    groups = {}
    keep = np.zeros_like(called)
    last = {}
    for i in np.argsort(times, kind='stable'):
        if called[i] and times[i]-last.get(stations[i], -100) < 24:
            groups[stations[i], last[stations[i]]].append(y[i])
            continue
        if called[i]:
            last[stations[i]] = times[i]
            keep[i] = True
            groups[stations[i], times[i]] = [y[i]]
    labels = np.array([1 if 1 in g else (-1 if -1 in g else 0) for g in groups.values()])
    assert sum(map(len, groups.values())) == called.sum()
    assert len(labels) == keep.sum()
    return keep, dict(cards=len(labels), positive=int((labels==1).sum()),
                      false=int((labels==0).sum()), unknown=int((labels==-1).sum()),
                      hits_in_updates=int(((y==1)&called&~keep).sum()))


def replay(series, info, h, lag, year, fits):
    blocks, sites, alarms, scores = [], [], {}, {}
    for k, s in series.items():
        if not np.isfinite(s[0][a.jan(year):min(a.N, a.jan(year+1))]).any():
            continue
        r = features(s, year, h, lag)
        blocks.append(r)
        sites.extend([info[k]['station']]*len(r))
        for name in ('lr', 'xgb'):
            p = np.full(len(r), -np.inf)
            thresholds = [1, 1]
            if fits[k]:
                fn, thresholds = fits[k][name]
                valid = r[:, 1] == 0
                if valid.any():
                    p[valid] = fn(r[valid])
            scores.setdefault(name, []).append(p)
            for q, t in zip(('90','95'), thresholds):
                alarms.setdefault(name+q, []).append(p > t)
    d, _, y = np.vstack(blocks)[:, :3].T
    alarms = {k: np.concatenate(v) for k,v in alarms.items()}
    results = {}
    for key, m in alarms.items():
        results[key] = measure(y, m)
        first, results[key]['grouped'] = group(sites, d, m, y)
        results[key+'_24h'] = measure(y, first)
    # Offline ranking only. Match LR's actual alert counts, including unknowns.
    for q in ('90','95'):
        count = int(alarms['lr'+q].sum())
        for name, parts in scores.items():
            p = np.concatenate(parts)
            order = np.lexsort((np.arange(len(d)), d, -p))
            assert np.isfinite(p).sum() >= count
            m = np.zeros(len(d), bool)
            m[order[:count]] = True
            results[name+q+'_rank'] = measure(y, m)
    return results


if __name__ == '__main__':
    series, info = a.read(True)
    out = dict(xgboost=xgb.__version__, params=params, original=a.digest(Path(a.__file__)), rows=[])
    for h in (24,48,72):
        for lag in (1,6):
            pool = {k: np.vstack([features(s, year, h, lag)
                    for year in range(info[k]['reference_year']+1, 2025)]) for k,s in series.items()}
            fits = {k: fit({j:r for j,r in pool.items() if info[j]['station'] != held['station']
                       and info[j]['name'] != held['name']}, info) for k,held in info.items()}
            for year in (2025,2026):
                res = replay(series, info, h, lag, year, fits)
                out['rows'].append(dict(lead=h, lag=lag, year=year, results=res))
                (root/'AlgaDoc-xgb-results.json').write_text(json.dumps(out, indent=2, allow_nan=False)+'\n')
