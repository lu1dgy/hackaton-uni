"""Paired retrospective audit of AlgaDoc's frozen Sentinel-3 OLCI probabilities."""
from pathlib import Path
import hashlib
import io
import json
import sys
import zipfile

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, logit
from sklearn.metrics import average_precision_score, roc_auc_score

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from modules.outlook import anomalies, features, lag_trial, power
from modules.outlook.forecast import archive, day, iso, load, read, DATA

OUT = ROOT / 'output/AlgaDoc-accuracy/AlgaDoc-accuracy.json'
POWER = DATA / 'AlgaDoc-POWER.zip'
KIN = 1414


def checksum(path):
    with path.open('rb') as src:
        return hashlib.file_digest(src, 'sha256').hexdigest()


def solar_departures(v, start, t):
    # Use the first channel in contrasts for departures divided by 5,
    # here in MJ per m² per day. No other channel is used for this arm.
    a = v.copy()
    a[:, 0] = v[:, 6]
    return anomalies.contrasts(a, start, t)[:, [0, 8]]


def available(ids, dates, h, x):
    """Extract features separately so missing controls never become zeros."""
    refreshed = x.copy()
    weather = np.full((len(ids), 16), np.nan)
    sun = np.full((len(ids), 2), np.nan)
    temp = np.full((len(ids), 1), np.nan)
    chl = np.full((len(ids), 1), np.nan)
    rates = [features.NAMES.index(f) for f in
             ('recent_season_rate', 'season_rate', 'recent_years_rate')]
    with zipfile.ZipFile(POWER) as z:
        for lake in np.unique(ids):
            key = str(int(lake))
            ix = np.flatnonzero(ids == lake)
            t = dates[ix].astype(int)
            a = load(archive(), key)
            X, ok, _, _ = features.build(a, read('lakes')[key], t, h)
            assert ok.all()
            b = logit(np.clip(X[:, rates], .01, .99))
            b[:, 1:] -= b[:, 0, None]
            refreshed[ix, :3] = b
            temp[ix, 0] = np.clip(X[:, features.NAMES.index('temperature_anomaly')] / 6, -3, 3)
            ratio = X[:, features.NAMES.index('chl_ratio')]
            chl[ix, 0] = np.clip(np.log((ratio + .1) / 1.1), -3, 3)
            if key + '.npz' in z.NameToInfo:
                meta, v = power.station(io.BytesIO(z.read(key + '.npz')))
                start = day(meta['start'])
                weather[ix] = anomalies.contrasts(v, start, t)
                sun[ix] = solar_departures(v, start, t)
    return refreshed, dict(weather=weather, solar=sun, weather_solar=np.c_[weather, sun],
                           cci_temperature=temp, cci_chlorophyll=chl,
                           cci_chlorophyll_temperature=np.c_[chl, temp])


def offset(X, logits, y, fit):
    # Same ridge penalty as meteorology.offset. Keep the exact base logits.
    eligible = fit & np.isfinite(X).all(axis=1)
    design, z, obs = X[eligible], logits[eligible], y[eligible]
    def loss(w):
        a = z + design @ w
        return ((np.logaddexp(0, a) - obs * a).sum() + 50 * (w @ w),
                design.T @ (expit(a) - obs) + 100 * w)
    solution = minimize(loss, np.zeros(X.shape[1]), method='L-BFGS-B', jac=True)
    if not solution.success:
        raise ValueError(solution.message)
    return expit(logits + X @ solution.x), dict(weights=solution.x.tolist(), n_fit=int(eligible.sum()))


def paired(reference, candidate, y, tile, ids, selection):
    m = selection & np.isfinite(candidate) & np.isfinite(reference)
    if not m.any():
        return {'weeks': 0}
    old = (reference[m] - y[m])**2
    new = (candidate[m] - y[m])**2
    groups, ix = np.unique(tile[m], return_inverse=True)
    ci = None
    if len(groups) >= 8:
        change = np.bincount(ix, weights=old-new)
        count = np.bincount(ix)
        draw = np.random.default_rng(1458).integers(len(groups), size=(3000, len(groups)))
        means = change[draw].sum(axis=1) / count[draw].sum(axis=1)
        ci = np.percentile(means, [2.5, 97.5]).tolist()
    return dict(weeks=int(m.sum()), lakes=len(np.unique(ids[m])), blocks=len(groups),
                events=int(y[m].sum()), reference_brier=float(old.mean()),
                candidate_brier=float(new.mean()), delta=float((old-new).mean()),
                relative_gain=float(1-new.mean()/old.mean()) if old.mean() else None,
                delta_ci95_blocks=ci)


def performance(p, y, dates, ids, sample, days):
    result = dict(weeks=len(y), lakes=len(np.unique(ids)), inputs=len(set(zip(ids, sample))),
                  first=iso(dates.min()), last=iso(dates.max()), events=int(y.sum()),
                  single_day_targets=int((days == 1).sum()), mean_p=float(p.mean()),
                  observed=float(y.mean()), bias=float((p-y).mean()),
                  brier=float(np.mean((p-y)**2)), roc_auc=None, average_precision=None)
    if len(np.unique(y)) == 2:
        result.update(roc_auc=float(roc_auc_score(y, p)),
                      average_precision=float(average_precision_score(y, p)))
    result['bins'] = []
    for i in range(10):
        m = np.minimum((10 * p).astype(int), 9) == i
        if m.any():
            result['bins'].append(dict(lower=i/10, n=int(m.sum()), mean_p=float(p[m].mean()),
                                       observed=float(y[m].mean())))
    result['illustrative_thresholds'] = {}
    for threshold in (.3, .5):
        alert = (p >= threshold)
        tp = int(y[alert].sum())
        result['illustrative_thresholds'][str(threshold)] = dict(
            true_positive=tp, false_positive=int(alert.sum())-tp, missed=int(y.sum())-tp,
            precision=tp/int(alert.sum()) if alert.any() else None,
            recall=tp/int(y.sum()) if y.sum() else None)
    return result


def audit(rows, h):
    r = np.asarray(rows)
    ids, d, tile, hold, days, y, sample, season = r[:, :8].T
    x = np.delete(r[:, 8:], [3, 4], axis=1)
    model = read('transfer')[str(h)]['olci']
    assert model['enabled']
    def score(x):
        return x @ model['weights'] + model['intercept']
    logits = score(x)
    p = expit(logits)
    fit = (d+h+6 < day('2021-01-01')) & (hold == 0)
    dev = (d >= day('2021-01-01')) & (d+h+6 < day('2022-01-01')) & (hold == 0)
    temporal = (d >= day('2022-01-01')) & (hold == 0)
    geo = (d >= day('2022-01-01')) & (hold == 1)
    assert not set(tile[fit | dev | temporal]) & set(tile[geo])
    assert (d[fit]+h+6).max() < d[dev].min() and (d[dev]+h+6).max() < d[geo | temporal].min()
    assert len(set(zip(ids, d))) == len(ids)
    expected = read('lag-test')[str(h)]['locked_transfer']['geographic']
    assert geo.sum() == expected['n']
    for a, name in [(p, 'brier'), (season, 'season_brier')]:
        assert abs(np.mean((a[geo]-y[geo])**2) - expected[name]) < 1e-10
    fresh_x, additions = available(ids, d, h, x)
    assert np.array_equal(fresh_x[:, 3:], x[:, 3:])
    candidates = dict(history_60d=expit(score(fresh_x)))
    report = {'fits': {}, 'splits': {}}
    for name, X in additions.items():
        candidates[name], report['fits'][name] = offset(X, logits, y, fit)
    for name, m in [('development_2021', dev), ('temporal_2022', temporal),
                    ('geographic_2022', geo), ('geographic_two_days_2022', geo & (days >= 2)),
                    ('kinneret_2022', geo & (ids == KIN))]:
        assert m.any()
        result = report['splits'][name] = {}
        result['olci'] = performance(p[m], y[m], d[m], ids[m], sample[m], days[m])
        result['olci_vs_season'] = paired(season, p, y, tile, ids, m)
        result['vs_olci'] = {k: paired(p, q, y, tile, ids, m) for k, q in candidates.items()}
        for combined, alone in [('weather_solar', 'weather'),
                                ('cci_chlorophyll_temperature', 'cci_chlorophyll')]:
            result[combined+'_vs_'+alone] = paired(candidates[alone], candidates[combined],
                                                  y, tile, ids, m)
    return report


if __name__ == '__main__':
    assert checksum(lag_trial.INPUT) == read('lag-test')['input_sha256']
    report = dict(historical=True, operational=False, seed=1458, bootstrap_draws=3000,
                  hashes={p.name: checksum(p) for p in
                          (lag_trial.INPUT, DATA/'AlgaDoc-water.zip', POWER,
                           DATA/'AlgaDoc-transfer.json', DATA/'AlgaDoc-lag-test.json')})
    for h, rows in lag_trial.collect().items():
        report[str(h)] = audit(rows, h)
    OUT.parent.mkdir(exist_ok=True, parents=True)
    OUT.write_text(json.dumps(report, allow_nan=False, indent=2) + '\n', encoding='utf-8')
    print(OUT)
