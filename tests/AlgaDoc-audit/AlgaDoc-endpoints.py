"""Check lake requests offline against the actual AlgaDoc Vercel bundle on its issue date."""
from collections import Counter
import csv
import datetime as dt
import json
import os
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
            windows = result['windows']
            check([w['lead'] for w in windows] == [14, 30], 'Missing horizons')
            for window in windows:
                h = str(window['lead'])
                check(window['status'] == row['status' + h], f'Status +{h}')
                expected = float(row['p' + h]) if row['p' + h] else None
                actual = window.get('probability')
                check(actual == expected, f'Probability +{h}: {actual} vs {expected}')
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
    check(report['aqua_outlook'] == counts.get('aqua_temperature_any', 0), 'Aqua total mismatch')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='AlgaDoc-endpoints-') as directory, \
            patch('requests.sessions.Session.request', side_effect=AssertionError('Unexpected HTTP')):
        audit(Path(directory))
