"""Independent checks of the operator station replay against approved USGS hours."""
import csv
import gzip
import json
import unittest
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'tasks/AlgaDoc-alerts'
DEMO = json.loads((ROOT / 'design/globe/assets/AlgaDoc-station-alerts.json').read_bytes())
ALERTS = DEMO['alerts']
HOUR = timedelta(hours=1)


class StationReplay(unittest.TestCase):
    def test_observed_outcomes(self):
        sensors = json.loads((BASE / 'AlgaDoc-extended.json').read_bytes())['sensors']
        p80 = {s['station']: s['p80'] for s in sensors.values()}
        readings = defaultdict(dict)
        source = ROOT / 'tasks/AlgaDoc-optical/AlgaDoc-hourly/AlgaDoc-release/AlgaDoc-hourly.csv.gz'
        with gzip.open(source, 'rt', encoding='utf-8-sig') as f:
            for row in csv.DictReader(f):
                station = row['station_id']
                if station in DEMO['stations'] and row['timestamp_utc'] >= '2024-12-31':
                    t = datetime.fromisoformat(row['timestamp_utc'].replace('Z', '+00:00'))
                    readings[station][t] = float(row['value'])
        self.assertEqual(DEMO['version'], 1)
        self.assertEqual(set(DEMO['stations']), {s for s, _, _ in ALERTS})
        self.assertEqual(len(set((s, t) for s, t, _ in ALERTS)), len(ALERTS))
        self.assertEqual(ALERTS, sorted(ALERTS, key=lambda r: (r[1], r[0])))
        for station, stamp, outcome in ALERTS:
            issue = datetime.strptime(stamp, '%Y-%m-%dT%H:%M:%S%z')
            self.assertIn(issue.hour, (0, 6, 12, 18))
            series = readings[station]
            self.assertTrue(all(issue - i * HOUR in series for i in range(1, 25)))
            self.assertLessEqual(series[issue - HOUR], p80[station])
            window = [series.get(issue + i * HOUR) for i in range(18, 32)]
            expected = -1
            if None not in window:
                expected = int(any(max(window[i:i+6]) <= p80[station] < min(window[i+6:i+9])
                                   for i in range(6)))
            self.assertEqual(outcome, expected, (station, stamp))

    def test_fixed_windows_and_unknowns(self):
        self.assertEqual(Counter(x[2] for x in ALERTS), {1: 36, 0: 1075, -1: 16})
        groups = defaultdict(list)
        for station, stamp, outcome in ALERTS:
            issue = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
            buckets = groups[station, issue.year]
            if not buckets or issue >= buckets[-1][0] + 24 * HOUR:
                buckets.append((issue, []))
            buckets[-1][1].append(outcome)
        cards = [ys for buckets in groups.values() for _, ys in buckets]
        self.assertEqual(len(cards), 468)
        self.assertEqual(Counter(ys[0] for ys in cards), {1: 18, 0: 442, -1: 8})
        self.assertEqual(Counter(1 if 1 in ys else min(ys) for ys in cards),
                         {1: 34, 0: 423, -1: 11})
        self.assertIn(['USGS-294643095035200', '2025-04-18T06:00:00Z', 0], ALERTS)
        self.assertIn(['USGS-294643095035200', '2025-04-18T18:00:00Z', 1], ALERTS)

    def test_comparison_uses_ranked_not_station_thresholds(self):
        experiment = json.loads((BASE / 'AlgaDoc-xgb-results.json').read_bytes())
        ranked = {(r['lead'], r['lag'], r['year']): r['results'] for r in experiment['rows']}
        rows = DEMO['comparison']
        self.assertEqual(sorted((r['lead'], r['lag'], r['year']) for r in rows),
                         list(product((24, 48, 72), (1, 6), (2025, 2026))))
        for r in rows:
            expected = ranked[r['lead'], r['lag'], r['year']]
            for model in ('lr', 'xgb'):
                result = expected[model + '90_rank']
                self.assertEqual(r['budget'], result['alerts'])
                self.assertEqual(r['events'], result['events'])
                self.assertEqual(r[model], result['detected'])
        main = [r for r in rows if r['lead'] == 24 and r['lag'] == 1]
        self.assertEqual([sum(r[key] for r in main) for key in ('events', 'budget', 'lr', 'xgb')],
                         [71, 1127, 37, 32])


if __name__ == '__main__':
    unittest.main()
