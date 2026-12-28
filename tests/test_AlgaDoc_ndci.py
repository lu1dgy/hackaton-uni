"""Global Sentinel-2 comparisons, day boundaries, delivery delays and portable cards."""
import datetime as dt
import json
from collections import Counter
from pathlib import Path
import statistics
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from modules.outlook import ndci
from modules.outlook.forecast import read, evaluate


class Comparison(unittest.TestCase):
    def test_station_duplicate_arrives_late_and_year_boundary(self):
        samples = [
            ['2026-12-01T00:01:00Z', '2026-12-01T01:00:00Z', -1],  # 46 days earlier
            ['2026-12-02T10:00:00Z', '2026-12-02T15:00:00Z', .1],  # 45
            ['2026-12-31T08:00:00Z', '2027-01-01T05:00:00Z', .1],
            ['2026-12-31T09:00:00Z', '2027-01-01T05:00:00Z', .5],
            ['2027-01-16T08:00:00Z', '2027-02-06T02:00:00+02:00', .25],
            ['2027-01-16T09:00:00Z', '2027-02-06T00:00:00.000001Z', -.25],
            ['2027-01-17T00:00:00Z', None, 1],
            ['2027-01-17T00:00:00Z', '2027-01-20', 1],
            ['2027-01-17T00:00:00Z', '2027-01-16T00:00:00Z', 1],
        ]
        cutoff = ndci.as_utc('2027-02-06T00:00:00Z')
        c = ndci.station_comparison(samples[::-1], cutoff)
        self.assertEqual((c['days'], c['prior_days'], c['age_days']), (4, 2, 21))
        self.assertEqual((c['prior_median'], c['delta'], c['flag']), (.2, .05, True))
        late = ndci.station_comparison(samples, cutoff + dt.timedelta(days=1))
        self.assertEqual(late['status'], 'stale')
        self.assertNotIn('flag', late)

    def test_lake_coverage_and_archive_receipt(self):
        def row(date, x, **kw):
            return dict(date=date, ndci_median=x, cells=20, coverage=.1) | kw
        h = dict(hydrolakes=100, days=[
            row('2026-11-10', .1), row('2026-12-24', .2), row('2026-12-25', .4),
            row('2026-12-26', .8, cells=19), row('2026-12-26', .8, coverage=.09999),
            row('2026-12-27', .1, available_at='2026-12-28T00:00:00.000001Z'),
            row('2026-12-23', .7, available_at=None),
            row('2026-12-28', .9)])
        def review(replay):
            return ndci.review(100,'2026-12-28',{},h,'2026-12-28',replay=replay)['lake']
        c = review(False)
        self.assertEqual((c['days'], c['day'], c['delta']), (3,'2026-12-25',.25))
        self.assertEqual(review(True), {'days':0, 'status':'no_available_days'})
        with self.assertRaises(ValueError):
            ndci.review(101, '2026-12-28', {}, h, '2026-12-28')

    def test_delayed_date_cannot_return_through_a_map_copy(self):
        history = dict(hydrolakes=66, days=[
            dict(date=d, ndci_median=.1, cells=30, coverage=.6)
            for d in ('2026-12-03','2026-12-09','2026-12-19')])
        history['days'][-1]['available_at'] = '2026-12-29T00:00:00.000001Z'
        spatial = dict(sensor='Sentinel-2 L2A', retrieved='2026-12-27',
                       optical=[dict(date='2026-12-19', p10_p50_p90=[.3,.4,.5], coverage=.6, cells=30)])
        def result():
            return ndci.review(66, '2026-12-29', {}, history, '2026-12-27', spatial, replay=True)['lake']
        self.assertEqual(result()['status'], 'insufficient_history')
        self.assertEqual(result()['day'], '2026-12-09')
        spatial['optical'][0]['date']='2026-12-26'
        self.assertEqual(result()['delta'], .3)
        spatial['optical_retrieved']='2026-12-30'
        self.assertEqual(result()['day'], '2026-12-09')

    def test_no_leak_to_replay(self):
        data = evaluate(1414,'2022-06-05',spatial=read('spatial-1414'))
        for key in ('station_ndci','optical_history','spatial'):
            self.assertNotIn(key, data)
        review = data['ndci_review']
        self.assertEqual(review['lake']['days'], 0)
        for row in review['stations']:
            self.assertEqual(row['comparison']['days'], 0)
            self.assertNotIn('validation', row)
            self.assertNotIn('simulated_weekly', row)

    def test_complete_atlas_by_id(self):
        book = json.loads((ROOT/'design/globe/assets/AlgaDoc-outlook.json').read_bytes())
        reviews = {**book['ndci_reviews'], **{k: v['ndci_review'] for k,v in book['examples'].items() if 'ndci_review' in v}}
        history = read('optical-history')
        self.assertTrue(set(history) <= set(reviews) <= set(book['catalogue']))
        issue = dt.date.fromisoformat(book['issued'])
        states = Counter()
        for k, h in history.items():
            data = reviews[k]
            self.assertFalse(data['model_input'])
            self.assertEqual(data['issued'], book['issued'])
            for point in data['stations']:
                self.assertEqual(read('point')[point['site']['site_id']]['lake_id'],int(k))
            days = {dt.date.fromisoformat(r['date']): r['ndci_median'] for r in h['days']}
            last = max(days)
            prior = [v for d,v in days.items() if 0 < (last-d).days <= 45]
            c = data['lake']
            self.assertEqual(c['day'], str(last))
            expected = 'stale' if (issue-last).days > 21 else 'insufficient_history' if len(prior)<2 else 'ok'
            self.assertEqual(c['status'], expected)
            states[expected] += 1
            if expected == 'ok':
                self.assertEqual(c['prior_days'], len(prior))
                self.assertEqual(c['delta'], round(days[last]-statistics.median(prior), 8))
                self.assertEqual(c['flag'], c['delta'] >= .05)
            else:
                self.assertNotIn('flag', c)
        if book['issued']=='2026-12-28' and len(history)==101:
            self.assertEqual(states, dict(ok=80, stale=14, insufficient_history=7))


if __name__ == '__main__':
    unittest.main()
