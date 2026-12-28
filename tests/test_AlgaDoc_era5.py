"""Calendar boundaries and archived model consistency for AlgaDoc ERA5."""
import gzip
import json
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modules.outlook.archive import DATA, day, iso, load
from modules.outlook.features import HORIZONS, NAMES, START, WX, bounds, build, weather_array
from modules.outlook.score import predict
from modules.outlook.sources import DAILY


ISSUE = day('2024-03-07')  # D−7 is leap day.


def series(lags):
    return dict(time=[iso(ISSUE - n) for n in lags], **{key: list(lags) for key in DAILY})


class ERA5Windows(unittest.TestCase):
    def test_every_day_has_exactly_one_weight(self):
        # Isolate each date, including dates just beyond the permitted window.
        lags = range(35, 4, -1)
        for lag in lags:
            with self.subTest(lag=lag):
                data = series(lags)
                data['shortwave_radiation_sum'] = [int(i == lag) for i in lags]
                row = weather_array(data, [ISSUE])[0]
                self.assertAlmostEqual(row[WX.index('sun_week')], 1/7 if 7 <= lag <= 13 else 0)
                self.assertAlmostEqual(row[WX.index('sun_previous3weeks')], 1/21 if 14 <= lag <= 34 else 0)

    def test_exact_28_days_and_partial_coverage(self):
        prev, current, following = weather_array(series(range(34, 6, -1)), [ISSUE-1, ISSUE, ISSUE+1])
        self.assertTrue(np.isfinite(current).all())
        self.assertEqual(current[WX.index('t_air_week')], 10)
        self.assertEqual(current[WX.index('t_air_previous3weeks')], 24)
        self.assertTrue(np.isfinite(prev[:8]).all() and np.isnan(prev[8:]).all())
        self.assertTrue(np.isnan(following[:8]).all() and np.isfinite(following[8:]).all())

    def test_gaps_are_never_filled_by_adjacent_dates(self):
        for absent in (7, 8, 13, 14, 15, 25, 34):
            with self.subTest(absent=absent):
                data = series([lag for lag in range(36, 3, -1) if lag != absent])
                row = weather_array(data, [ISSUE])[0]
                bad, good = (row[:8], row[8:]) if absent < 14 else (row[8:], row[:8])
                self.assertTrue(np.isnan(bad).all() and np.isfinite(good).all())
        data = series(range(34, 6, -1))
        data['precipitation_sum'][-1] = None
        row = weather_array(data, [ISSUE])[0]
        self.assertTrue(np.isnan(row[WX.index('rain_week')]))
        self.assertTrue(np.isfinite(row[WX.index('rain_previous3weeks')]))

    def test_incomplete_or_ambiguous_series(self):
        for data in (None, {}, {'time': []}, {'time': [iso(ISSUE-7)]}):
            self.assertTrue(np.isnan(weather_array(data, [ISSUE])).all())
        data = series(range(34, 6, -1))
        data['precipitation_sum'].pop()
        self.assertTrue(np.isnan(weather_array(data, [ISSUE])).all())
        for lags in ([34, 33, 33, 32], [34, 32, 33]):
            with self.assertRaises(ValueError):
                weather_array(series(lags), [ISSUE])


class KinneretHindcast(unittest.TestCase):
    def test_missing_last_day_suppresses_only_the_weather_experiment(self):
        from modules.outlook.forecast import evaluate
        with ZipFile(DATA / 'AlgaDoc-ERA5.zip') as z:
            climate = json.loads(z.read('1414.json'))
        issue = '2022-07-03'
        full = evaluate(1414, issue, climate=climate)
        self.assertEqual(full['era5']['end'], '2022-06-26')
        daily = climate['daily']
        daily['shortwave_radiation_sum'][daily['time'].index('2022-06-26')] = None
        missing = evaluate(1414, issue, climate=climate)
        self.assertNotIn('era5', missing)
        for a, b in zip(full['windows'], missing['windows']):
            self.assertIn('weather_experiment', a)
            self.assertNotIn('weather_experiment', b)
            self.assertEqual((a['mode'], a['probability']), (b['mode'], b['probability']))

    def test_saved_era5_scores_match_the_archived_weeks(self):
        """Score the frozen trees with the deployed inference path, without the training cache."""
        with ZipFile(DATA / 'AlgaDoc-ERA5.zip') as z:
            daily = json.loads(z.read('1414.json'))['daily']
        with ZipFile(DATA / 'AlgaDoc-water.zip') as z:
            history = load(z, 1414)
        meta = json.loads((DATA / 'AlgaDoc-lakes.json').read_bytes())['1414']
        scores = json.loads((DATA / 'AlgaDoc-weather-scores.json').read_bytes())
        with gzip.open(DATA / 'AlgaDoc-weather-models.json.gz') as f:
            models = json.load(f)
        for lead in HORIZONS:
            with self.subTest(lead=lead):
                key = 'weather' + str(lead)
                t = np.arange(START, day('2023-01-01')-lead-6, 7)
                t = t[t >= day('2021-01-01')]
                chl, days = bounds(history, t, lead)
                x, valid, p80, _ = build(history, meta, t, lead, daily)
                use = valid & (days > 0) & np.isfinite(x[:, -len(WX):]).all(axis=1)
                observed = chl[use] > p80
                estimates = np.array([predict(models[key], dict(zip(NAMES, row))) for row in x[use]])
                ref = scores[key]['kinneret']
                self.assertEqual(len(observed), ref['n'])
                self.assertEqual(observed.sum(), ref['positives'])
                self.assertAlmostEqual(float(np.mean((estimates-observed)**2)), ref['brier'], places=10)


if __name__ == '__main__':
    unittest.main()
