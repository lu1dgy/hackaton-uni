"""Independent checks of AlgaDoc monthly weather analogues by lagged RONI."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modules.outlook import enso_weather as weather
from modules.outlook.enso_index import index


class WeatherContext(unittest.TestCase):
    def test_kinneret_against_nasa_point_api(self):
        # Independent NASA POWER monthly point API, UTC, 32.8078 N 35.5901 E.
        # Each January 1981–2025 uses the preceding July as its RONI centre
        # for a December issue. Rain here is the monthly mean daily rate.
        jan_air = [8.06, 9.09, 5.96, 9.41, 10.5, 9.39, 9.81, 8.81, 6.21, 6.94,
                   8.99, 5.89, 7.52, 11.19, 8.95, 9.08, 10.36, 8.83, 10.61, 7.91,
                   9.74, 7.45, 10.39, 9.17, 9.24, 9.19, 8.43, 6.65, 9.43, 11.66,
                   9.99, 8.24, 9.27, 10.65, 9.03, 8.82, 8.31, 10.25, 9.19, 8.77,
                   11.67, 8.65, 11.45, 11.43, 10.86]
        jan_rain = [6.22, 3.99, 4.41, 2.6, 1.95, 1.96, 2.9, 2.74, 1.13, 2.9,
                    1.45, 3.47, 2.3, 2.77, .84, 3.95, 2.26, 3.57, 1.32, 6.13,
                    1.61, 3.91, 2.67, 5.87, 2.44, 2.67, 3.65, 3.14, .8, 3.79,
                    2.36, 5.08, 6.26, .29, 1.92, 2.1, .9, 3., 2.46, 2.85,
                    1.7, 1.87, .61, 1.66, .17]
        july = index()['values']
        roni = np.array([july[f'{year}-07'] for year in range(1980, 2025)])
        expected = {}
        for name, group in [('warm', roni >= .5), ('neutral', abs(roni) < .5), ('cold', roni <= -.5)]:
            expected[name] = dict(years=int(group.sum()),
                                  air_c=round(np.mean(np.array(jan_air)[group]), 2),
                                  rain_mm=round(7 * np.mean(np.array(jan_rain)[group]), 2))
        for lead in (14, 30):
            row = weather.context(1414, '2026-12-28', lead)
            self.assertEqual(row['target_month'], 1)
            self.assertEqual(row['grid'], [33.0, 35.625])
            self.assertEqual(row['bands'], expected)
            self.assertEqual((row['air_delta_c'], row['rain_delta_mm']), (-.37, -4.1))

    def test_global_support_and_coordinates(self):
        catalogue = json.loads(weather.CATALOGUE.read_bytes())['catalogue']
        data = weather._data()
        self.assertEqual(catalogue.keys(), data['locations'].keys())
        for key, item in catalogue.items():
            lat, lon = item[2:4]
            y, x = data['cells'][data['locations'][key]]
            self.assertLessEqual(abs(y - lat), .25)
            self.assertLessEqual(abs((x - lon + 180) % 360 - 180), .3125)
        counts = np.array(data['columns'][::3])
        self.assertEqual(counts.shape, (3, 36, len(data['cells'])))
        self.assertTrue((counts.sum(axis=0) == 45).all())
        self.assertTrue((counts >= 3).all())
        self.assertEqual(weather._cell(0, 180), weather._cell(0, -180))

    def test_target_week_midpoint_and_lag(self):
        values = index()['values']
        for issue, month in [('2027-01-27', 3), ('2028-01-27', 2)]:
            row = weather.context(1414, issue, 30)
            self.assertEqual(row['target_month'], month)
            # Either target month from a January issue uses the previous August.
            count = sum(values[f'{year}-08'] >= .5 for year in range(1980, 2025))
            self.assertEqual(row['warm_years'], count)
        self.assertIsNone(weather.context(1414, '2025-12-01', 14))
        self.assertIsNone(weather.context(1414, '2026-12-01', 1))
        self.assertIsNone(weather.context(-1, '2026-12-01', 14))

    def test_suppress_incomplete_or_sparse_groups(self):
        series = np.array([[[10, 2]], [[11, 1]], [[12, np.nan]],
                           [[9, 1]], [[11, 3]], [[10, 2]], [[9, 1]]])
        totals = weather._totals(series, [.5, 1, 2, 0, -.4, .4, -.5])
        self.assertEqual([col[0] for col in totals], [2, 2100, 300, 3, 3000, 600, 1, 900, 100])
        data = dict(locations={'1': 0}, cells=[[0., 0.]], columns=[[col] for col in totals])
        with patch.object(weather, '_data', return_value=data):
            row = weather.context(1, '2027-01-01', 14)
        self.assertIsNone(row['air_delta_c'])
        self.assertIsNone(row['rain_delta_mm'])
        self.assertIsNone(row['bands']['warm']['air_c'])
        self.assertIsNone(row['bands']['cold']['rain_mm'])
        self.assertEqual(row['bands']['neutral'], dict(years=3, air_c=10, rain_mm=14))


if __name__ == '__main__':
    unittest.main()
