"""Check the AlgaDoc lake evidence against the original local archives."""
import gzip
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modules.outlook import solutions


class Selection(unittest.TestCase):
    def test_nutrient_totals_limits_and_highest_priority_recent_form(self):
        records = dict(
            columns='date station analyte unit source qualifier value reported_bound id'.split(),
            observations=[
                ['2025-05-30', 'A', 'total_phosphorus', 'mg P/L', 'a', 'eq', '3', '', '01'],
                ['2025-05-31', 'B', 'total_phosphorus', 'mg P/L', 'b', 'lt', '', '0.1', '02'],
                ['2025-05-29', 'A', 'total_nitrogen', 'mg N/L', 'a', 'eq', '0', '', '03'],
                ['2025-06-01', 'A', 'nitrate', 'mg N/L', 'a', 'eq', '1', '', '04'],
                ['2025-06-02', 'B', 'nitrite', 'mg N/L', 'b', 'eq', '2', '', '05'],
                ['2025-06-03', 'B', 'phosphate_unspecified', 'mg P/L', 'b', 'eq', '2', '', '06'],
                ['2025-06-05', 'C', 'total_phosphorus', 'mg P/L', 'c', 'eq', '9', '', '07'],
            ])
        samples = solutions.nutrients(records, '2025-06-03')
        self.assertEqual([r['analyte'] for r in samples],
                         ['total_phosphorus', 'total_nitrogen', 'nitrite'])
        self.assertEqual(samples[0], dict(date='2025-05-31', station='B', source='b',
                                        analyte='total_phosphorus', unit='mg P/L',
                                        value=None, bound=0.1))
        self.assertEqual(samples[1]['value'], 0)
        self.assertIsNone(samples[1]['bound'])
        records['observations'].reverse()
        self.assertEqual(solutions.nutrients(records, '2025-06-03'), samples)

    def test_inflow_is_separate_from_withdrawal_and_outflow(self):
        records = dict(flows=[
            dict(kind='irrigation_withdrawal', series=[['2025-02-01', 100]]),
            dict(kind='outflow', series=[['2025-02-01', 10]]),
            dict(kind='inflow', unit='m3/s', source='test', method='operator_computed',
                 series=[['2025-02-02', 0], ['2025-02-03', 5]])])
        self.assertIsNone(solutions.inflow(records, '2025-02-01'))
        self.assertEqual(solutions.inflow(records, '2025-02-02'), dict(
            kind='inflow', unit='m3/s', source='test', method='operator_computed',
            first='2025-02-02', latest=['2025-02-02', 0], n=1))

    def test_partial_catalogue_with_earlier_sampling_cutoff(self):
        subset = solutions.build('2024-12-31', {77: [], '1282': [], '158103': []})
        self.assertEqual(set(subset['lakes']), {'77', '1282', '158103'})
        self.assertNotIn('inflow', subset['lakes']['77'])
        self.assertNotIn('taxa', subset['lakes']['158103'])
        self.assertTrue(subset['lakes']['1282']['nutrients'])
        for lake in subset['lakes'].values():
            for sample in lake.get('nutrients', ()):
                self.assertLessEqual(sample['date'], subset['issued'])


class Publication(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.atlas = json.loads((solutions.ASSETS / 'AlgaDoc-outlook.json').read_bytes())
        cls.data = solutions.build(cls.atlas['issued'], cls.atlas['catalogue'])

    def test_published_file_covers_the_catalogue_and_rebuilds(self):
        self.assertEqual(self.data, json.loads(solutions.OUTPUT.read_bytes()))
        self.assertEqual(self.data['version'], 1)
        self.assertLessEqual(self.data['lakes'].keys(), self.atlas['catalogue'].keys())
        self.assertTrue(all(self.data['lakes'].values()))
        self.assertTrue(all(s['label'] and s['url'].startswith('https://')
                            for s in self.data['sources'].values()))

    def test_residence_and_inflow_match_water_context_without_imputation(self):
        with gzip.open(solutions.DATA / 'AlgaDoc-water-context.json.gz') as source:
            context = json.load(source)
        for key, info in context.items():
            if key not in self.atlas['catalogue']:
                continue
            lake = self.data['lakes'].get(key, {})
            x = info.get('exchange', {})
            if x.get('status') == 'estimated':
                self.assertEqual(lake['residence'], x['residence_days'])
            else:
                self.assertNotIn('residence', lake)
            series = [s for s in x.get('records', ()) if s['kind'] == 'inflow']
            if not series:
                self.assertNotIn('inflow', lake)
            elif all(s['latest'][0] <= self.data['issued'] for s in series):
                self.assertEqual(lake['inflow'], max(series, key=lambda s: s['latest'][0]))

    def test_occurrences_keep_all_dates_and_codes_by_lake_and_source(self):
        archive = json.loads((solutions.ASSETS / 'AlgaDoc-occurrences.json').read_bytes())
        reference = json.loads((solutions.ASSETS / 'AlgaDoc-taxa.json').read_bytes())
        for key in self.atlas['catalogue']:
            expected = {tuple(r[:3]) for r in archive['lakes'].get(key, ())
                        if r[0] <= self.data['issued']}
            records = self.data['lakes'].get(key, {}).get('taxa', [])
            self.assertEqual([tuple(r) for r in records], sorted(expected, reverse=True))
            for _, code, source in records:
                self.assertEqual(reference[code]['name'], archive['names'][code])
                self.assertEqual(self.data['sources'][source]['url'], archive['sources'][source]['url'])

    def test_nutrients_keep_units_sources_and_detection_limits(self):
        for lake in self.data['lakes'].values():
            records = lake.get('nutrients', [])
            self.assertLessEqual(len(records), 3)
            self.assertEqual(len(records), len({r['analyte'] for r in records}))
            for row in records:
                self.assertLessEqual(row['date'], self.data['issued'])
                self.assertTrue(row['station'])
                self.assertIn(row['source'], self.data['sources'])
                self.assertIn(row['unit'], ('mg P/L', 'mg N/L'))
                self.assertNotEqual(row['value'] is None, row['bound'] is None)


if __name__ == '__main__':
    unittest.main()
