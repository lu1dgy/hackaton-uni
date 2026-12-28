"""Check lake requests offline against the actual AlgaDoc Vercel bundle on its issue date."""
from collections import Counter
import csv
import datetime as dt
import json
import os
from statistics import median
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

SITE = Path(__file__).resolve().parents[2] / 'AlgaDoc-site'
sys.path[:0] = [str(SITE), str(SITE / 'design/globe')]


def check(condition, message):
    if not condition:
        raise ValueError(message)


def audit(folder):
    os.environ['ALGADOC_CACHE_DIR'] = str(folder)
    os.environ['ALGADOC_RESEARCH'] = str(folder / 'research')
    os.environ.pop('VERCEL', None)
    import outlook
    from modules.outlook import forecast, live, spatial, evidence

    with (SITE / 'public/AlgaDoc-outlook.csv').open(encoding='utf-8-sig') as stream:
        lakes = list(csv.DictReader(stream))
    issued = dt.date.fromisoformat(lakes[0]['issue_UTC'])
    atlas = json.loads((SITE/'public/assets/AlgaDoc-outlook.json').read_bytes())
    reviews = {**atlas['ndci_reviews'], **{k:r['ndci_review'] for k,r in atlas['examples'].items() if 'ndci_review' in r}}
    counts = forecast.read('support')['counts']
    check(outlook.enabled, 'Forecast data missing from bundle')
    # Reproduce the dated release even if another UTC day has begun.
    for module in (outlook, forecast, live, spatial, evidence):
        module.utc = lambda: issued
    seen = set()
    failures = []
    report = Counter()
    for row in lakes:
        i = int(row['hydrolakes'])
        check(i not in seen, f'Duplicate ID {i}')
        seen.add(i)
        try:
            code, result = outlook.lookup(f'lake_id={i}', folder)
            check(code == 200 and result['lake_id'] == i, f'HTTP {code}')
            check(result['issued'] == str(issued), 'Wrong date')
            json.dumps(result, allow_nan=False)
            review = result.get('ndci_review')
            check(review == reviews.get(str(i)), 'Mismatch between API and portable Sentinel-2 comparison')
            if review:
                check(not review['model_input'], 'Optical comparison must remain independent')
                lake = review.get('lake')
                if lake:
                    report['ndci_' + lake['status']] += 1
                for point in review['stations']:
                    report['point_' + point['comparison']['status']] += 1
                    check('samples' not in point, 'Unnecessary raw point records')
            windows = result['windows']
            c = result.get('olci_comparison', {})
            chosen = c.get('screened')
            if chosen:
                report['olci_screened'] += 1
                latest = result['water_since_2023']['olci']['latest']
                report['olci_different_date'] += chosen['date'] != latest[0]
                age = (issued - dt.date.fromisoformat(chosen['date'])).days
                check(3 <= age <= 30 and chosen['valid'] >= max(3, chosen['total']/4), 'Screened sample')
                if 'previous' in c:
                    report['olci_rate'] += 1
                    gap = (dt.date.fromisoformat(chosen['date']) - dt.date.fromisoformat(c['previous']['date'])).days
                    check(1 <= gap <= 14 and gap == c['elapsed_days'], 'Observation gap')
                    check(c['change_per_day'] == round((chosen['mean']-c['previous']['mean'])/gap, 6), 'Mean change')
                if 'reference_median' in c:
                    report['olci_season'] += 1
                    seasons = c['reference']
                    check(len(seasons) >= 2 and sum(len(v['dates']) for v in seasons) >= 4, 'Season support')
                    check(all(d < chosen['date'] for v in seasons for d in v['dates']), 'Future reference')
                    check(c['reference_median'] == round(median(v['median'] for v in seasons), 6), 'Season weighting')
            check([w['lead'] for w in windows] == [14, 30], 'Missing horizons')
            check(result['enso'] == atlas['enso'], 'NOAA release mismatch')
            stage = result.get('level_forecast')
            check(stage == atlas['level_forecasts'].get(str(i)), 'Level result differs offline')
            if stage:
                report['level_series'] += 1
                report['level_applied_any'] += any(v['applied'] for v in stage['windows'])
                report['level_candidate_any'] += any(v['candidate'] is not None for v in stage['windows'])
                for w, rec in zip(windows, stage['windows']):
                    h = str(w['lead'])
                    check(row['stage_status'+h] == rec['status'], 'Level status')
                    check(rec['lead'] == w['lead'], 'Level horizon')
                    value = rec['candidate'] if rec['applied'] else rec['baseline']
                    check(w['enso']['baseline'] == value, 'Wrong order of forecast adjustments')
                    check(not rec['applied'] or (rec['complete'] and rec['validation']['passed']),
                          'Unvalidated level correction')
            check(result['enso']['month'] == row['roni_month'], 'RONI centre')
            cell, *estimates = atlas['enso_windows'][str(i)]
            weather = atlas['enso_cells'][cell]
            for j, window in enumerate(windows):
                e = window['enso']
                check(e['weather'] == weather[j % len(weather)], 'POWER cell mismatch')
                check(e['status'] == row['enso_status'+str(window['lead'])], 'ENSO status')
                if estimates[j] is not None:
                    check(estimates[j] == {k:v for k,v in e.items() if k != 'weather'}, 'ENSO portable forecast')
                else:
                    check(e['status']=='no_forecast' and e['candidate'] is None, 'Spurious ENSO estimate')
                for field, suffix in [('baseline', '_without_enso'), ('candidate', '_enso_scenario')]:
                    number = row['p'+str(window['lead'])+suffix]
                    check(e[field] == (float(number) if number else None), 'ENSO export mismatch')
                check(window.get('probability') == e['candidate' if e['applied'] else 'baseline'], 'Unverified correction')
            report['enso_weather_any'] += any(w['enso']['weather'] and w['enso']['weather']['air_delta_c'] is not None for w in windows)
            report['enso_candidate_any'] += any(w['enso']['candidate'] is not None for w in windows)
            report['enso_applied_any'] += any(w['enso']['applied'] for w in windows)
            for window in windows:
                h = str(window['lead'])
                check(window['status'] == row['status' + h], f'Status +{h}')
                expected = float(row['p' + h]) if row['p' + h] else None
                actual = window.get('probability')
                check(actual == expected, f'Probability +{h}: {actual} vs {expected}')
                if window.get('mode') == 'olci':
                    check(chosen and (chosen['date'], chosen['mean'], chosen['valid']) ==
                          (window['input_date'], window['input_mean'], window['input_n']), 'Sensor attribution')
            for field in ('aqua_outlook', 'level_tracks', 'paired_depths', 'optical_history'):
                report[field] += bool(result.get(field))
            # A partial refresh with no usable air values must leave the archived forecast intact.
            if result.get('aqua_outlook') or i in (1414, 78, 16, 805):
                update = dict(power=dict(issued=str(issued),
                              aqua={h: dict(air={}, controls=[]) for h in ('14', '30')}))
                with patch.object(live, 'cached', return_value=update):
                    code, updated = outlook.lookup(f'lake_id={i}', folder)
                check(code == 200, f'Partial refresh HTTP {code}')
                check(updated.get('aqua_outlook') == result.get('aqua_outlook'), 'Fallback lost')
                check(updated.get('history_days') == result.get('history_days'), 'Archive lost')
                json.dumps(updated, allow_nan=False)
                report['partial_refresh'] += 1
        except (KeyError, TypeError, ValueError, IndexError, OverflowError) as error:
            failures.append((i, str(error)))
    print(json.dumps(dict(issued=str(issued), lakes=len(seen), counts=report,
                          errors=len(failures), examples=failures[:10]), ensure_ascii=False))
    check(not failures, 'Invalid lake responses')
    for label in ('enso_candidate_any','enso_weather_any','enso_applied_any',
                  'level_series','level_candidate_any','level_applied_any'):
        check(report[label] == counts[label], label+' total mismatch')
    check(report['aqua_outlook'] == counts.get('aqua_temperature_any', 0), 'Aqua total mismatch')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='AlgaDoc-endpoints-') as directory, \
            patch('requests.sessions.Session.request', side_effect=AssertionError('Unexpected HTTP')):
        audit(Path(directory))
