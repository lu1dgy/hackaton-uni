"""Station identity, receipt history and out-of-time NDCI checks for AlgaDoc."""
import csv
import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modules.outlook import point
from modules.water import history_export
from modules.outlook.archive import day
from modules.outlook.ndci import as_utc, station_comparison


class StationTiming(unittest.TestCase):
    def test_midnight_receipts_missing_and_delayed_duplicate(self):
        samples = [
            ['2023-10-01T08:00:00Z', '2023-10-02T00:00:00Z', 0.1],
            ['2023-10-01T11:00:00Z', '2023-10-02T00:00:00.000001Z', 0.9],
            ['2023-10-02T00:00:00Z', '2023-10-02T00:00:00Z', -0.1],
            ['2023-10-02T11:00:00Z', None, 0.8],
        ]
        rows = point.timeline(samples)
        first = day('2023-10-01')
        np.testing.assert_array_equal(point.daily(rows, first+1), [[first, 0.1]])
        np.testing.assert_array_equal(point.daily(rows, first+2), [[first, 0.5], [first+1, -0.1]])
        # A scene acquired at 08:00 is still unavailable at 00:00 two dates later.
        simulated = point.timeline(samples, simulated=True)
        self.assertEqual(len(point.daily(simulated, first+2)), 0)
        self.assertEqual(len(point.daily(simulated, first+3)), 2)

    def test_training_labels_and_features_respect_separate_cutoffs(self):
        issue = day('2025-01-01')
        dates = np.arange(day('2016-01-01'), issue)
        rows = np.column_stack((dates, np.full(len(dates), 0.2), dates+1))
        # The training outcome for 2023-12-10 +14 days is not received until 2024.
        target = day('2023-12-24')
        rows[(dates >= target) & (dates < target+7), 2] = point.SPLIT+1
        pairs = dict((t, y) for t, y, *_ in point.pairs(rows, issue, 14))
        self.assertNotIn(target-14, pairs)
        self.assertIn(target-21, pairs)
        self.assertIn(day('2024-01-07'), pairs)
        # Late receipts cannot influence the feature vector even if known by training time.
        cutoff = day('2023-12-31')
        before = point.inputs(rows, cutoff, 14)
        rows[dates >= target, 1] = -0.9
        np.testing.assert_array_equal(point.inputs(rows, cutoff, 14), before)
        self.assertFalse(np.array_equal(point.inputs(rows, point.SPLIT+1, 14), before))

    def test_verified_series_can_produce_a_current_estimate(self):
        issue = day('2026-01-01')
        dates = np.arange(day('2015-01-01'), issue, 5)
        rows = np.column_stack((dates, np.sin(dates/28), dates+1))
        weekly, _ = point.evaluate(rows, issue)
        self.assertEqual([w['lead'] for w in weekly], [14, 30])
        self.assertTrue(all(np.isfinite(w['ndci']) for w in weekly))
        # A test-only series cannot rescue a training set received after the split.
        rows[dates < point.SPLIT, 2] = point.SPLIT+1
        withheld, counts = point.evaluate(rows, issue)
        self.assertEqual(withheld, [])
        self.assertTrue(all(c['n_train'] == 0 and c['n_test'] > 0 for c in counts))


class StationImport(unittest.TestCase):
    def test_filter_pixels_area_receipt_and_identity(self):
        base = dict(site_id='test', reservoir_id='area', lat='0', lon='0', total_pixels='25',
                    valid_pixels='20', area_m2='10000', observed_at='2026-07-08T12:30:00+02:00',
                    available_at='2026-07-09T18:23:11.456789Z', ndci='-0.03')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'AlgaDoc-water.csv'

            def read(*overrides):
                with path.open('w', newline='') as f:
                    writer = csv.DictWriter(f, fieldnames=list(base))
                    writer.writeheader()
                    writer.writerow(base)
                    for extra in overrides:
                        writer.writerow({**base, **extra})
                return point.read_rows(path)

            samples, site = read(dict(valid_pixels=19), dict(valid_pixels=26), dict(total_pixels=26),
                                 dict(area_m2=9000), dict(ndci='nan'), dict(available_at=''),
                                 dict(observed_at='2026-07-08T12:30:00'))
            self.assertEqual(len(samples), 2)
            self.assertEqual(samples[0][:2], ['2026-07-08T10:30:00+00:00', '2026-07-09T18:23:11.456789+00:00'])
            self.assertIsNone(samples[1][1])
            with self.assertRaises(ValueError):
                read(dict(site_id='another'))
            with self.assertRaises(ValueError):
                read(dict(available_at='2026-07-07T12:00:00Z'))
            self.assertEqual(point.bind_station(site, dict(site, lake_id=345), {}, {})[0], 345)
            with self.assertRaises(ValueError):
                point.bind_station(site, site, {}, {})
            with self.assertRaises(ValueError):
                point.bind_station(site, dict(site, lake_id=345), {'area': {'Hylak_id': 3}}, {})
            with self.assertRaises(ValueError):
                point.bind_station(site, dict(site, lake_id=345), {}, {'area': [[[1,1], [1,2], [2,2], [1,1]]]})

    def test_open_water_snapshots_and_utc_availability(self):
        issued = as_utc('2026-12-28T00:00:00Z')
        points = point.build('2026-12-28')
        with history_export.SUMMARY.open(encoding='utf-8-sig') as f:
            summary = {r['site_id']: r for r in csv.DictReader(f)}
        for name, lake, days, pairs, delta in [
            ('malawi-open', 18, 9, 1, 0.20061),
            ('titicaca-open', 78, 14, 6, 0.00111),
            ('garda-open', 1282, 7, 3, -0.11299),
        ]:
            with self.subTest(name=name):
                data = history_export.archive(point.ROOT / name)
                record, survey = points[name], summary[name]
                area = data['lake_context']
                self.assertEqual((record['lake_id'], area['lake_id']), (lake, lake))
                self.assertEqual((record['days'], record['weekly']), (0, []))
                self.assertEqual(len(data['days']), days)
                self.assertEqual(int(survey['usable_days']), days)
                self.assertEqual(int(survey['scenes_checked']), len(data['scenes']))
                self.assertEqual(float(survey['latest_ndci']), data['days'][-1]['ndci'])
                self.assertEqual(len(area['matches']), pairs)
                by_date = {r['observed_at'][:10]: r['scene_id'] for r in data['days']}
                for date, row in area['matches'].items():
                    self.assertIn(by_date[date], row['scenes'])
                    self.assertGreaterEqual(row['coverage'], 0.1)
                self.assertNotIn('lake_id', data['site'])  # Backfill keeps its four original keys.
                with self.assertRaises(ValueError):
                    history_export.survey_id(dict(data['site'], lat=data['site']['lat']+0.001))
                self.assertEqual(station_comparison(record['samples'], issued)['status'], 'no_available_days')
                comparison = station_comparison(record['samples'], issued+dt.timedelta(days=1))
                self.assertEqual((comparison['days'], comparison['delta']), (days, delta))

    def test_archived_points_and_simulated_results_are_separate(self):
        points = point.build('2026-12-28')
        self.assertEqual(points['tahoe']['lake_id'], 792)
        self.assertEqual(points['kinneret-control']['lake_id'], 1414)
        station = points['kinneret-tal-a']
        self.assertEqual((station['lake_id'], station['days']), (1414, 599))
        self.assertFalse(station['weekly'])
        self.assertEqual([w['n_test'] for w in station['validation']['strict']], [0, 0])
        self.assertEqual([w['lead'] for w in station['simulated_weekly']], [14, 30])
        self.assertTrue(all('ndci' not in w for w in station['simulated_weekly']))
        cutoff = as_utc('2026-12-28T00:00:00Z')
        self.assertEqual(station_comparison(station['samples'], cutoff)['delta'], 0.061585)
        self.assertEqual(station_comparison(points['tahoe']['samples'], cutoff)['delta'], 0.00456)
        self.assertEqual(station_comparison(points['kinneret-control']['samples'], cutoff)['status'], 'stale')
        for record in points.values():
            before_import = cutoff - dt.timedelta(days=1)
            self.assertEqual(station_comparison(record['samples'], before_import)['days'], 0)


if __name__ == '__main__':
    unittest.main()
