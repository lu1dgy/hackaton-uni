"""Frozen per-lake RONI sensitivity, screened on 2017–20, checked on subsequent years.
Run python3 -B -m modules.outlook.train_enso after refreshing the input series.
"""
import datetime as dt
import gzip
import hashlib
import json
import zipfile
from functools import lru_cache

import numpy as np

from .archive import DATA, day, iso, load
from .enso import CCI, GLCD, LAG, centre, index, model_key
from .features import HORIZONS, START, MIN_REF, MIN_SEASON, bounds, phase

SCREEN_END = day('2021-01-01')
END = {CCI: day('2023-01-01'), GLCD: day('2025-01-01')}


@lru_cache(maxsize=None)
def calendar(product, lead):
    # Nonoverlapping Monday–Sunday targets. Index is determined by issue, not outcome.
    t = np.arange(day('2002-01-07'), END[product]-6, 7)
    mid = [dt.date.fromisoformat(iso(d+3)) for d in t]
    values = index()['values']
    x = np.array([values[centre(iso(d-lead))] for d in t])
    return t, x, np.array([d.month-1 for d in mid]), np.array([d.year for d in mid])


def fit_slope(x, y, month):
    """Shrink a within-month logistic score towards zero, quarterly deviations towards the lake."""
    def mean(v):
        total = np.bincount(month, weights=v, minlength=12)
        n = np.bincount(month, minlength=12)
        return (total / np.maximum(n, 1))[month]
    u, p = x - mean(x), mean(y)
    score = np.bincount(month//3, weights=u*(y-p), minlength=4)
    info = np.bincount(month//3, weights=u*u*p*(1-p), minlength=4)
    overall = score.sum() / (info.sum()+16.)
    return np.round((score+12.*overall)/(info+12.), 8)


def seasonal(a, p80, target, lead, product, *, cutoff_days=60):
    """Same local rolling rates as features.build and modelfeatures.build; no future records."""
    t = a[:,0]
    recent = t >= START
    theta = phase(t)
    if product == CCI:
        theta = theta.astype(int)
    delta = np.abs((phase(target+3)[:,None]-theta[None,:]+182.62125)%365.2425-182.62125)
    in_season = delta <= 28
    exceed = a[:,1] > p80
    reference = in_season & ~recent
    n = reference.sum(axis=1)
    prior = (reference & exceed).sum(axis=1)/np.maximum(n, 1)
    use = in_season & recent & (t <= target[:,None]-lead-cutoff_days)
    p = ((use & exceed).sum(axis=1)+prior*15)/(use.sum(axis=1)+15)
    return np.round(p, 5), n >= MIN_SEASON


def stats(rows):
    if not len(rows):
        return None
    years = np.unique(rows[:,0])
    return dict(weeks=len(rows), years=len(years), baseline_brier=round(float(rows[:,1].mean()), 8),
                brier=round(float(rows[:,2].mean()), 8),
                wins=sum(int(r[:,2].mean() < r[:,1].mean()) for y in years for r in [rows[rows[:,0]==y]]))


def train(a, product, lead):
    if product == GLCD:
        a = a[a[:,0] >= day('2002-01-01')]
    ref = a[a[:,0] < START]
    if len(ref) < MIN_REF or np.ptp(ref[:,0]) < 730:
        return
    p50, p80 = np.percentile(ref[:,1], [50,80])
    if p50 >= p80 or p80 <= 0:
        return
    t, x, month, years = calendar(product, lead)
    median, n = bounds(a, t, 0)
    y = (median > p80).astype(float)
    train_mask = (t+6 < START) & (n >= 2)
    z = x[train_mask]
    yrs = years[train_mask]
    events = y[train_mask]
    if (len(z) < 60 or len(set(yrs)) < 8 or min(events.sum(),len(z)-events.sum()) < 8
            or min(len(set(yrs[z>=.5])), len(set(yrs[z<=-.5]))) < 2):
        return
    slopes = fit_slope(z, events, month[train_mask])
    support = dict(weeks=len(z), years=len(set(yrs)), min=float(z.min()), max=float(z.max()))
    test = ((t-lead >= START) & (n>=2) & (x>=z.min()) & (x<=z.max())
            & ((t+6<SCREEN_END) | (t-lead>=SCREEN_END)))
    p, ok = seasonal(a, p80, t[test], lead, product)
    p = p[ok]
    adjust = slopes[month[test][ok]//3]*x[test][ok]
    pred = np.round(p/(p+(1-p)*np.exp(-adjust)),5)
    outcome = y[test][ok]
    rows = np.column_stack((years[test][ok], (outcome-p)**2, (outcome-pred)**2))
    dev = stats(rows[rows[:,0]<2021])
    later = rows[rows[:,0]>=2021]
    validation = stats(later)
    selected = bool(dev and dev['weeks']>=24 and dev['years']>=3 and dev['wins']>=2
                    and dev['brier']<dev['baseline_brier'])
    record = dict(p80=round(float(p80),5), support=support, slopes=slopes.tolist(),
                  screen=dev, selected=selected, validation=validation, enabled=False)
    return record, later


def evaluate_group(records, held):
    # Evaluate the 2017–20 selection as a group before any local test vetoes.
    group = [held[i] for i,r in records.items() if r['selected'] and len(held[i])]
    combined = np.concatenate(group) if group else np.empty((0,3))
    report = stats(combined)
    passed = bool(len(group)>=20 and report and report['years']>=2
                  and report['brier']<report['baseline_brier'] and report['wins']*2>report['years'])
    for r in records.values():
        v = r['validation']
        r['enabled'] = bool(passed and r['selected'] and v and v['weeks']>=20 and v['years']>=2
                            and v['brier']<v['baseline_brier'] and v['wins']*2>=v['years'])
    return dict(fitted=len(records), screened=len(group), test=report, passed=passed,
                enabled=sum(r['enabled'] for r in records.values()))


def run():
    artifact = dict(schema='AlgaDoc-enso/1', lag_months=LAG, models={})
    report = dict(schema='AlgaDoc-enso-test/1', lag_months=LAG, training='2002–2016',
                  screening='2017–2020', test_end={p:iso(v-1) for p,v in END.items()},
                  validation_start='2021-01-01', sources={}, groups={})
    for product, name in [(CCI,'water'), (GLCD,'GLCD')]:
        path = DATA/f'AlgaDoc-{name}.zip'
        report['sources'][name] = hashlib.sha256(path.read_bytes()).hexdigest()
        with zipfile.ZipFile(path) as z:
            for lead in HORIZONS:
                key = model_key(product, lead)
                records = artifact['models'][key] = {}
                held = {}
                for i in z.namelist():
                    a = load(z,i) if product==CCI else np.frombuffer(z.read(i),'<f4').reshape(3,-1).T.astype(float)
                    item = train(a, product, lead)
                    if item:
                        records[i], held[i] = item
                report['groups'][key] = evaluate_group(records, held)
                print(key, report['groups'][key], records.get('1414'), flush=True)
    report['sources']['RONI'] = hashlib.sha256((DATA/'AlgaDoc-roni.json').read_bytes()).hexdigest()
    buf = json.dumps(artifact, allow_nan=False, separators=(',',':')).encode()
    report['models_sha256'] = hashlib.sha256(buf).hexdigest()
    (DATA/'AlgaDoc-enso-models.json.gz').write_bytes(gzip.compress(buf, mtime=0))
    (DATA/'AlgaDoc-enso-test.json').write_text(json.dumps(report,allow_nan=False,indent=2)+'\n')


if __name__ == '__main__':
    run()
