"""Offline AlgaDoc forecast audit. Run with the research environment and python -B.

Requires the release data, its training matrix ($ALGADOC_RESEARCH/matrix.npy),
NumPy, SciPy and scikit-learn. The optional --current-cache analysis uses a
moving OLCI download directory. Nothing is written. Diagnostic slices do not
change deployment gates, and are not independent validation of today's forecasts.
"""
from collections import defaultdict
import argparse
import csv
from datetime import date
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np
from scipy.optimize import minimize_scalar
from sklearn.linear_model import Ridge

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from modules.outlook import relative, train_water_weather, water_weather
from modules.outlook.anomalies import contrasts
from modules.outlook.archive import CACHE, DATA, day, iso, load
from modules.outlook.features import NAMES, build, phase
from modules.outlook.forecast import archive, read
from modules.outlook.power import station
from modules.outlook.prepare import held
from modules.outlook.train import metrics

LAKES = read('lakes')
ISSUED = read('support')['issued']
HORIZONS = (14, 30)


def tile(i):
    lat, lon = LAKES[str(int(i))][:2]
    return int((lat + 90) // 5), int((lon + 180) // 5)


def splits(a, lead):
    ids, t, _, excluded = a[:, :4].T
    fit = (excluded == 0) & (t + lead + 6 < day('2021-01-01'))
    dev = (excluded == 0) & (t >= day('2021-01-01')) & (t + lead + 6 < day('2022-01-01'))
    test = t >= day('2022-01-01')
    geo = test & (excluded == 1)
    assert (t[test] + lead + 6 <= day('2022-12-31')).all()
    assert not set(map(tile, set(ids[fit | dev]))) & set(map(tile, set(ids[geo])))
    return fit, {'development': dev, 'test': test, 'geographic': geo}


def cluster_interval(ids, gain):
    """Resample 5-degree blocks, retaining equal weighting per lake."""
    lakes, idx = np.unique(ids, return_inverse=True)
    per_lake = np.bincount(idx, weights=gain) / np.bincount(idx)
    _, blocks = np.unique([tile(i) for i in lakes], axis=0, return_inverse=True)
    totals = np.bincount(blocks, weights=per_lake)
    counts = np.bincount(blocks)
    draw = np.random.default_rng(918).integers(len(counts), size=(10000, len(counts)))
    return np.percentile(totals[draw].sum(axis=1) / counts[draw].sum(axis=1), [2.5, 97.5])


def temperature():
    samples = train_water_weather.samples()
    for lead in HORIZONS:
        report = read('water-weather')[f'temperature{lead}']
        a = samples[samples[:, 2] == lead]
        ids, t, _, _, _, y = a[:, :6].T
        fit, checks = splits(a, lead)
        stop = 8 + len(water_weather.INPUTS)
        f = dict(zip(water_weather.INPUTS, a[:, 8:stop].T))
        x, baseline = water_weather.regressors(f, a[:, stop:], 'temperature')

        def train(columns):
            return Ridge(alpha=120, fit_intercept=False).fit(columns[fit], (y - baseline)[fit]).coef_

        weights = train(x)
        np.testing.assert_allclose(weights, report['weights'], atol=1e-7)
        error = np.abs(water_weather.amount('temperature', baseline, x @ weights) - y)
        control = np.abs(water_weather.amount('temperature', baseline, x[:, :8] @ train(x[:, :8])) - y)
        seasonal = np.abs(baseline - y)
        q80 = np.quantile(error[checks['development']], .8, method='higher')
        np.testing.assert_allclose(q80, report['q80'], atol=1e-7)
        near = np.abs((phase(t) - phase(day(ISSUED)) + 182.62125) % 365.2425 - 182.62125) <= 28
        for name, mask in checks.items():
            r = report[name]
            assert mask.sum() == r['n'] and len(set(ids[mask])) == r['lakes']
            np.testing.assert_allclose([v[mask].mean() for v in (error, seasonal, control)],
                                       [r['mae'], r['seasonal_mae'], r['control_mae']], atol=1e-7)
        geo = checks['geographic']
        ci = cluster_interval(ids[geo], (control - error)[geo])
        print(f'POWER +{lead}, geographic control MAE minus model MAE, block CI95 {ci.round(4)} °C')
        for label, k in [('2022 held out', geo), ('within 28 days of release season', geo & near)]:
            print(f'  {label}: {k.sum()} weeks, {len(set(ids[k]))} lakes, {len(set(map(tile, ids[k])))} blocks, '
                  f'MAE {error[k].mean():.4f} vs seasonal {seasonal[k].mean():.4f} °C')


def optical(current):
    data = np.load(CACHE / 'matrix.npy', mmap_mode='r', allow_pickle=False)
    groups = {str(int(g[0, 0])):g for g in np.split(data, np.flatnonzero(np.diff(data[:, 0])) + 1)}
    history = read('relative-history')
    if current:
        from modules.outlook.fresh import olci
        history = {}
        for key, b in olci()[0].items():
            if key not in groups:
                continue
            valid = (b[:, 1] >= np.maximum(3, b[:, 2] * .25)) & (b[:, 3] >= .01) & (b[:, 3] <= 300)
            if valid.sum() >= 3:
                history[key] = [(iso(d), v) for d, v in b[valid][:, [0, 3]]]
    print('OLCI', 'moving cache' if current else 'release', len(history), 'lakes,',
          sum(map(len, history.values())), 'distinct lake dates')
    rows = []
    for key, values in history.items():
        dates = np.array([day(d) for d, _ in values])
        assert np.all(np.diff(dates) > 0)
        a = groups[key]
        end = np.searchsorted(dates, a[:, 1] - 30)
        last = np.searchsorted(dates, a[:, 1] - 3, side='right') - 1
        for j in np.flatnonzero((end >= 3) & (last >= end)):
            t = a[j, 1]
            d = dates[last[j]]
            assert t - 30 <= d <= t - 3 and dates[end[j] - 1] < t - 30
            x = relative.deviation(values[last[j]][1], t - d, [v for _, v in values[:end[j]]])
            rows.append([*a[j, :6], a[j, 6 + NAMES.index('recent_season_rate')], x, d])
    for lead in HORIZONS:
        a = np.array([r for r in rows if r[2] == lead])
        ids, _, _, _, _, y, base, signal, when = a.T
        fit, checks = splits(a, lead)
        prior = np.log(np.clip(base, 1e-9, 1 - 1e-9) / np.clip(1 - base, 1e-9, 1 - 1e-9))

        def loss(beta):
            z = prior[fit] + beta * signal[fit]
            return (np.logaddexp(0, z) - y[fit] * z).sum() + 10 * beta ** 2

        beta = minimize_scalar(loss).x
        pred = np.array([relative.adjusted(p, x, beta) for p, x in zip(base, signal)])
        report = read('relative')[str(lead)]
        inputs = set(zip(ids[fit], when[fit]))
        if not current:
            assert fit.sum() == report['train'] and len(inputs) == report['train_inputs']
            np.testing.assert_allclose(beta, report['coefficient'], atol=1e-7)
        print(f'  +{lead}, training {fit.sum()} windows and {len(inputs)} unique inputs, beta {beta:.6f}')
        passed = fit.sum() >= 200 and beta > 0
        for name, mask in checks.items():
            assert not inputs.intersection(zip(ids[mask], when[mask]))
            s = metrics(y[mask], pred[mask], base[mask], ids[mask])
            if not current:
                for field in ('brier', 'season_brier', 'n', 'lakes', 'lake_ci95'):
                    np.testing.assert_allclose(s[field], report[name][field], atol=1e-7)
            passed = passed and s['lakes'] >= 20 and s['brier'] < s['season_brier']
            if name == 'test':
                passed = passed and s['lake_ci95'][0] > 0
            print(f"    {name}, {s['lakes']} lakes, Brier {s['brier']:.6f} vs {s['season_brier']:.6f}")
        if not current:
            assert passed == report['enabled']
        print('    eligible under protocol', bool(passed))


def matched_issue():
    """Diagnostic on dates and lakes analogous to this release, with truncated CCI."""
    issue = date.fromisoformat(ISSUED)
    try:
        when = day(str(issue.replace(year=2022)))
    except ValueError:  # No 29 February in the evaluation year
        return
    if when + 36 > day('2022-12-31'):
        when = day(str(issue.replace(year=2021)))
    lag = day(ISSUED) - day('2022-12-31')
    if lag <= 60:
        return
    groups = defaultdict(list)
    with ZipFile(DATA / 'AlgaDoc-POWER.zip') as z, (DATA / 'AlgaDoc-outlook.csv').open(encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            key = row['hydrolakes']
            if ISSUED not in read('power-anomalies').get(key, {}) or key not in LAKES:
                continue
            info, weather = station(BytesIO(z.read(key + '.npz')))
            x = contrasts(weather, day(info['start']), [when])[0]
            if not np.isfinite(x).all():
                continue
            a = load(archive(), key)
            for lead in HORIZONS:
                if row[f'product{lead}'] != 'Lakes_cci':
                    continue
                future = a[(a[:, 0] >= when + lead) & (a[:, 0] <= when + lead + 6), 2]
                result = build(a[a[:, 0] <= when - lag], LAKES[key], [when], lead)
                if not len(future) or not result or not result[1][0]:
                    continue
                features = dict(zip(NAMES, result[0][0]))
                predictors, baseline = water_weather.regressors(features, x, 'temperature')
                weights = read('water-weather')[f'temperature{lead}']['weights']
                pred = water_weather.amount('temperature', baseline, predictors @ weights)
                y = np.median(future)
                groups[lead].append((held(*LAKES[key][:2]), abs(y - pred), abs(y - baseline)))
    for lead, rows in groups.items():
        keep, err, base = np.array(rows).T
        for label, mask in [('all', keep >= 0), ('held out', keep > 0)]:
            if mask.any():
                print(f'Diagnostic {iso(when)} +{lead}, {lag} days since CCI cutoff, {label}, {mask.sum()} lakes: '
                      f'MAE {err[mask].mean():.4f} vs seasonal {base[mask].mean():.4f} °C')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--current-cache', action='store_true', help='Compare against locally collected OLCI')
    args = parser.parse_args()
    print('AlgaDoc forecast audit, release', ISSUED)
    optical(False)
    if args.current_cache:
        optical(True)
    temperature()
    matched_issue()
