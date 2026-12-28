"""Independent Sentinel-2 NDCI histories and conditional weekly checks at fixed stations."""
import csv
import datetime as dt
import json
from statistics import median

import numpy as np

from ..water.history_export import survey_id
from .archive import DATA, EPOCH, day, iso
from .evidence import inside
from .features import HORIZONS, phase
from .ndci import as_utc
from .spatial import utc

ROOT = DATA.parents[1] / 'water/history'
GLOBE = DATA.parents[2] / 'design/globe'
SPLIT = day('2024-01-01')
DELAY = dt.timedelta(hours=48)
NAMES = {'kinneret-tal-a': 'Station A', 'kinneret-control': 'Control point', 'tahoe': 'Tahoe station'}


def identity(row):
    site = {k: row[k] for k in ('site_id', 'reservoir_id')}
    site.update(lat=float(row['lat']), lon=float(row['lon']))
    if not (site['site_id'] and site['reservoir_id'] and
            -90 <= site['lat'] <= 90 and -180 <= site['lon'] <= 180):
        raise ValueError('Invalid station identifiers or coordinates')
    return site


def read_rows(path):
    """Keep individual acquisition and receipt times until the issue cutoff is known."""
    samples = []
    station = None
    with path.open(encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            site = identity(r)
            if station is not None and site != station:
                raise ValueError(f'Mixed station identifiers in {path}')
            station = site
            if not (int(r['total_pixels']) == 25 and 20 <= int(r['valid_pixels']) <= 25
                    and float(r['area_m2']) == 10000):
                continue
            value = float(r['ndci'])
            observed = as_utc(r['observed_at'])
            received = as_utc(r.get('available_at'))
            if observed is None or not -1 <= value <= 1:
                continue
            if received is not None and received < observed:
                raise ValueError(f'Receipt precedes observation in {path}')
            samples.append([observed.isoformat(), received.isoformat() if received else None, value])
    return sorted(samples, key=lambda row: row[0]), station


def bind_station(station, manifest, lakes, shorelines):
    """Use an explicit HydroLAKES ID. A nearest centroid can belong to another water body."""
    if identity(manifest) != station:
        raise ValueError('Station coordinates or identifiers differ from manifest')
    key = station['reservoir_id']
    mapped = lakes.get(key, {}).get('Hylak_id') or survey_id(station)
    lake_id = manifest.get('lake_id', mapped)
    if type(lake_id) is not int or lake_id <= 0 or (mapped is not None and mapped != lake_id):
        raise ValueError(f'Missing or inconsistent HydroLAKES ID for {key}')
    if key in shorelines and not inside(shorelines[key], station['lon'], station['lat']):
        raise ValueError(f'Station outside {key}')
    site_id = station['site_id']
    name = manifest.get('name') or NAMES.get(site_id) or site_id.replace('-', ' ').title()
    return lake_id, dict(station, name=name)


def timeline(samples, simulated=False):
    """Store the earliest UTC midnight at which each observation may be used."""
    rows = []
    for observed_at, available_at, value in samples:
        observed = as_utc(observed_at)
        received = observed + DELAY if simulated else as_utc(available_at)
        if received is None or received < observed:
            continue
        obs_day = (observed.date() - EPOCH).days
        ready = (received.date() - EPOCH).days + int(received.time() != dt.time())
        rows.append((obs_day, value, max(obs_day + 1, ready)))
    return np.asarray(rows, dtype=float).reshape(-1, 3)


def daily(rows, cutoff):
    """Apply the receipt filter first so late duplicates cannot change earlier medians."""
    a = rows[rows[:, 2] <= cutoff, :2]
    if len(a) < 2 or np.all(np.diff(a[:, 0]) > 0):
        return a
    by_day = {}
    for d, x in a:
        by_day.setdefault(d, []).append(x)
    return np.array([(d, median(by_day[d])) for d in sorted(by_day)])


def inputs(rows, t, h):
    history = daily(rows, t)
    if len(history) < 90 or t - history[-1, 0] > 21:
        return
    rng = (phase(history[:, 0]) - phase(t + h + 3) + 182.62125) % 365.2425 - 182.62125
    comp = history[(np.abs(rng) <= 30) & (history[:, 0] < t - 180)]
    if len(comp) < 10:
        return
    recent = history[history[:, 0] >= t - 45]
    base = float(np.median(comp[:, 1]))
    phi = float(phase(t + h + 3) * 2 * np.pi / 365.2425)
    vals = recent[:, 1]
    return np.array([base, np.sin(phi), np.cos(phi), np.sin(2*phi), np.cos(2*phi), vals[-1],
                     np.median(vals), np.std(vals), (vals[-1]-vals[0])/max(1, recent[-1, 0]-recent[0, 0]),
                     t-recent[-1, 0], len(vals)])


def pairs(rows, issue, h):
    # Training weekly medians are frozen at the split. Test outcomes may mature later.
    training = daily(rows, min(SPLIT, issue))
    testing = daily(rows, issue)
    for t in range(day('2019-01-06'), issue-h-6, 7):
        if t < SPLIT <= t+h+6:
            continue
        labels = training if t < SPLIT else testing
        future = labels[(labels[:, 0] >= t+h) & (labels[:, 0] < t+h+7), 1]
        if len(future):
            x = inputs(rows, t, h)
            if x is not None:
                yield [t, np.median(future), *x]


def evaluate(rows, issue, simulated=False):
    weekly, counts = [], []
    for h in HORIZONS:
        examples = list(pairs(rows, issue, h))
        n = sum(r[0] < SPLIT for r in examples)
        count = dict(lead=h, n_train=n, n_test=len(examples)-n)
        counts.append(count)
        if n < 80 or len(examples)-n < 40:
            continue
        m = np.array(examples)
        x, y = m[:, 2:], m[:, 1]
        center = x[:n].mean(axis=0)
        scale = np.maximum(1e-7, x[:n].std(axis=0))
        intercept = y[:n].mean()
        xf = (x[:n]-center)/scale
        coeff = np.linalg.solve(xf.T@xf + 50*np.eye(xf.shape[1]), xf.T@(y[:n]-intercept))

        def pred(values):
            return (values-center)/scale@coeff + intercept

        residual = y[n:] - pred(x[n:])
        item = dict(**count, mae=float(abs(residual).mean()),
                    baseline_mae=float(np.abs(y[n:]-x[n:, 0]).mean()),
                    p10_p90_residual=np.percentile(residual, [10, 90]).tolist())
        # Never publish current estimates from a simulated receipt history.
        if not simulated:
            item.update(intercept=float(intercept), coeff=coeff.tolist(), center=center.tolist(), scale=scale.tolist())
            current = inputs(rows, issue, h)
            if current is not None:
                item.update(ndci=float(pred(current)), baseline=float(current[0]))
        weekly.append(item)
    return weekly, counts


def train(samples, station, date):
    issue = day(date)
    actual = timeline(samples)
    known = daily(actual, issue)
    weekly, strict = evaluate(actual, issue)
    simulated_weekly, simulated = evaluate(timeline(samples, simulated=True), issue, simulated=True)
    return dict(site=station, days=len(known), last=iso(known[-1, 0]) if len(known) else None,
                last_ndci=float(known[-1, 1]) if len(known) else None, issued=date, samples=samples,
                weekly=weekly, simulated_weekly=simulated_weekly,
                validation=dict(split=iso(SPLIT), strict=strict, simulated=simulated,
                                simulated_delay_hours=int(DELAY.total_seconds()/3600)))


def build(date):
    lakes = json.loads((GLOBE/'assets/depths.json').read_bytes())
    shorelines = json.loads((GLOBE/'shorelines.json').read_bytes())
    output = {}
    for path in sorted(ROOT.glob('*/AlgaDoc-water.csv')):
        samples, station = read_rows(path)
        if not samples:
            continue
        manifest = json.loads((path.parent/'AlgaDoc-manifest.json').read_bytes())
        lake_id, site = bind_station(station, manifest['site'], lakes, shorelines)
        if site['site_id'] in output:
            raise ValueError(f'Duplicate station identifier in {path}')
        output[site['site_id']] = dict(lake_id=lake_id, **train(samples, site, date))
    return output


def run():
    output = build(utc().isoformat())
    for key, result in output.items():
        print(key, result['days'], result['validation'])
    (DATA/'AlgaDoc-point.json').write_text(json.dumps(output, separators=(',', ':'), allow_nan=False)+'\n')


if __name__ == '__main__':
    run()
