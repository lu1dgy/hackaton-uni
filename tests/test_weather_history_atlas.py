"""Regression tests for the AlgaDoc archive that ships inside the globe."""
import csv
import gzip
import json
import unittest
from pathlib import Path

from modules.weather.history import build_atlas


class WeatherArchiveTests(unittest.TestCase):
    def test_portable_asset_is_current(self):
        data = json.loads(build_atlas.OUTPUT.read_text(encoding='utf-8'))
        self.assertEqual(data, json.loads(json.dumps(build_atlas.build(), allow_nan=False)))
        self.assertEqual(data['site']['site_id'], 'kinneret-tal-a')
        self.assertEqual(data['cell'], [32.75, 35.5])
        self.assertEqual(data['windows'], [24, 72, 168])
        self.assertEqual(len(data['rows']), 1096)
        self.assertEqual(data['gaps'], {})
        self.assertEqual(data['references']['2000-01'][0], [0] * 4 + [None] * 4)
        self.assertEqual(data['references']['2018-12'][0][:4], [18] * 4)

    def test_all_display_values_match_yasha_windows(self):
        data = json.loads(build_atlas.OUTPUT.read_text(encoding='utf-8'))
        source = Path(build_atlas.__file__).parent / 'data/extended-all/AlgaDoc-weather-windows.csv.gz'
        checked = 0
        with gzip.open(source, 'rt', encoding='utf-8') as file:
            for row in csv.DictReader(file):
                year_month = row['event'][:7]
                index = data['windows'].index(int(row['window_hours']))
                recorded = data['rows'][row['event']][index]
                reference = data['references'][year_month][index]
                for i, metric in enumerate(data['columns']):
                    self.assertAlmostEqual(recorded[i], float(row[metric]), places=6)
                    if i == 4:
                        continue
                    self.assertEqual(reference[i], int(row[metric + '_prior_years']))
                    for value, name in [(reference[i+4], '_prior_month_median'), (recorded[i+5], '_deviation')]:
                        raw = row[metric + name]
                        if raw:
                            self.assertLessEqual(abs(float(raw) - value), 0.00000051)
                        else:
                            self.assertIsNone(value)
                checked += 1
        self.assertEqual(checked, 3288)
