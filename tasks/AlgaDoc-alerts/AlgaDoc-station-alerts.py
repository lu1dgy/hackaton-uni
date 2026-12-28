"""Rebuild the station demo from frozen LR fits, USGS observations and saved comparisons."""
import importlib.util
import json
from collections import Counter
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
TARGET = HERE.parents[1] / 'design/globe/assets/AlgaDoc-station-alerts.json'
YEARS = (2025, 2026)


def check(condition, context):
    if not condition:
        raise ValueError(f"Inconsistent station replay: {context}")


def comparison(cohorts, experiment):
    """Equal alert counts per year. The annual ranking is retrospective only."""
    output = []
    for row in experiment['rows']:
        h, lag, year = row['lead'], row['lag'], row['year']
        original = cohorts[h, lag]['years'][str(year)]['combined']['water']
        results = row['results']
        for field in ('alerts', 'events', 'detected', 'false_alerts', 'unverified', 'missed'):
            check(original[field] == results['lr90'][field], (h, lag, year, field))
        budget = original['alerts']
        events = original['all_events']
        for model in ('lr90_rank', 'xgb90_rank'):
            score = results[model]
            check(score['alerts'] == budget == score['detected'] + score['false_alerts']
                  + score['unverified'], (h, lag, year, model, 'budget'))
            check(score['events'] == events == score['detected'] + score['missed'],
                  (h, lag, year, model, 'events'))
        output.append(dict(lead=h, lag=lag, year=year, events=events, budget=budget,
                           lr=results['lr90_rank']['detected'], xgb=results['xgb90_rank']['detected']))
    check(sorted((r['lead'], r['lag'], r['year']) for r in output)
          == list(product((24, 48, 72), (1, 6), YEARS)), 'comparison coverage')
    return output


def check_groups(rows, results):
    """Verify a fixed 24 h window per station. Call once per UTC year."""
    starts = {}
    groups = []
    for station, issue, outcome in rows:
        t = datetime.fromisoformat(issue)
        if station not in starts or t - starts[station][0] >= timedelta(hours=24):
            groups.append([])
            starts[station] = (t, groups[-1])
        starts[station][1].append(outcome)
    first = Counter(g[0] for g in groups)
    expected = results['lr90_24h']
    check((first[1], first[0], first[-1]) == (expected['detected'], expected['false_alerts'],
                                            expected['unverified']), 'first alert only')
    grouped = dict(cards=len(groups), positive=sum(1 in g for g in groups),
                   false=sum(all(x == 0 for x in g) for g in groups),
                   unknown=sum(1 not in g and -1 in g for g in groups),
                   hits_in_updates=sum(g[1:].count(1) for g in groups))
    check(grouped == results['lr90']['grouped'], 'grouped alerts')


def replay(hourly, cohort, series, sensors, year):
    """Replay station-specific P90 thresholds, without fitting or annual ranking."""
    rows = []
    stats = cohort['years'][str(year)]
    for key, site in stats['sites'].items():
        station = sensors[key]['station']
        fit = cohort['fits'][key]
        check(station not in fit['stations'], 'station leakage')
        model = fit['models']['water']
        table = hourly.table(series[key], year, 24, 1)
        p = hourly.expit(table[:, 4:] @ model['coefficients'] + model['intercept'])
        called = (table[:, 1] == 0) & (p > model['threshold'])
        counts = Counter(table[called, 2])
        expected = site['water']
        check((counts[1], counts[0], counts[-1]) == (expected['detected'], expected['false_alerts'],
                                                    expected['unverified']), (station, year))
        for hour, _, outcome in table[called, :3]:
            issue = hourly.T0 + timedelta(hours=int(hour))
            rows.append([station, issue.strftime('%Y-%m-%dT%H:%M:%SZ'), int(outcome)])
    return sorted(rows, key=lambda r: (r[1], r[0]))


def build():
    extended = json.loads((HERE / 'AlgaDoc-extended.json').read_bytes())
    experiment = json.loads((HERE / 'AlgaDoc-xgb-results.json').read_bytes())
    path = HERE / 'AlgaDoc-hourly.py'
    spec = importlib.util.spec_from_file_location('hourly', path)
    hourly = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hourly)
    check(hourly.digest(path) == extended['script_sha256'] == experiment['original'], path.name)
    for name, sha in extended['input_sha256'].items():
        folder = hourly.SOURCE.parent if name == 'AlgaDoc-early.csv.gz' else hourly.SOURCE
        check(hourly.digest(folder / name) == sha, name)
    hourly.T0 = hourly.T0.replace(year=2018)
    hourly.N = hourly.hour(hourly.END)
    series, sensors = hourly.read(extended=True)
    check(sensors == extended['sensors'], 'reference years and P80')
    cohorts = {(r['lead'], r['lag']): r for r in extended['records']}
    alerts = []
    for year in YEARS:
        rows = replay(hourly, cohorts[24, 1], series, sensors, year)
        result = next(r['results'] for r in experiment['rows']
                      if (r['lead'], r['lag'], r['year']) == (24, 1, year))
        check_groups(rows, result)
        alerts.extend(rows)
    check(Counter(r[2] for r in alerts) == {1: 36, 0: 1075, -1: 16}, 'P90 outcomes')
    used = {r[0] for r in alerts}
    stations = {s['station']: s['name'] for s in sensors.values() if s['station'] in used}
    audit = json.loads((hourly.SOURCE / 'AlgaDoc-audit.json').read_bytes())
    return dict(version=1, source=audit['inputs']['catalogue-32321.json']['url'],
                stations=stations, alerts=alerts, comparison=comparison(cohorts, experiment),
                provenance=dict(parameter='USGS 32321', cutoff=audit['cutoff_exclusive'],
                                alerts='LR P90, +24 h, lag 1 h, retrospective UTC issues',
                                comparison='Annual ranking at LR P90 alert count',
                                xgboost=experiment['xgboost']))


if __name__ == '__main__':
    data = build()
    TARGET.write_text(json.dumps(data, separators=(',', ':'), allow_nan=False) + '\n')
    print(TARGET.name, len(data['alerts']), 'alerts,', len(data['comparison']), 'comparisons')
