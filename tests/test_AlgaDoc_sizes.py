"""Field-level provenance and missing values in the AlgaDoc public reference."""
import json
import unittest
from collections import Counter

from modules.outlook import taxa


class ReferenceSizes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads((taxa.ROOT / "modules/risk/species.json").read_bytes())
        cls.rows = taxa.catalogue(cls.raw, json.loads(taxa.ENGLISH.read_bytes()))

    def test_export_and_coverage(self):
        self.assertEqual(self.rows, json.loads(taxa.DEST.read_bytes()))
        self.assertGreaterEqual(len(self.rows), 89)
        measured = Counter()
        for row in self.rows.values():
            self.assertEqual(row['size_unit'], 'µm')
            self.assertFalse(row['size'].keys() & row['size_gaps'].keys())
            measured.update({key.split('_')[0] for key in row['size']})
            for lo, hi, status, source in row['size'].values():
                self.assertTrue(row['sources'][source].startswith('https://'))
            for refs in row['size_gaps'].values():
                for source in refs:
                    self.assertIn(source, row['sources'])
        for kind, minimum in [('cell', 89), ('colony', 15), ('chain', 5), ('filament', 16), ('bundle', 1)]:
            self.assertGreaterEqual(measured[kind], minimum)

    def test_no_lost_or_fabricated_source_measurements(self):
        for raw in self.raw:
            row = self.rows[raw['code']]
            keys = row['size'].keys() | row['size_gaps'].keys()
            for f in taxa.FIELDS:
                key = f.replace('filament_', 'chain_') if f.replace('filament_', 'chain_') in keys else f
                status = raw[f + '_status']
                if status == 'no_data':
                    self.assertIn(key, row['size_gaps'])
                elif status == 'not_applicable':
                    self.assertNotIn(key, keys)
                else:
                    self.assertEqual(row['size'][key], [raw[f + '_min_um'], raw[f + '_max_um'],
                                                         status, raw[f + '_source_id']])

    def test_distinct_structures_and_local_study(self):
        self.assertEqual(self.rows['F09']['size']['colony_span'], [140, 140, 'reported_mean', 'MORPH-31'])
        self.assertIn('chain_length', self.rows['F09']['size_gaps'])
        self.assertEqual(self.rows['M10']['size']['chain_length'][:2], [None, 2000])
        self.assertIn('chain_width', self.rows['M10']['size_gaps'])
        self.assertEqual(self.rows['C08']['size']['bundle_length'][:2], [None, 20000])
        self.assertEqual(self.rows['C08']['size']['filament_length'][:2], [147, 301])
        sea = self.rows['M46']
        self.assertEqual(sea['size']['colony_diameter'][:2], [None, 9000])
        example, = sea['size_examples']
        self.assertEqual((example['period'], example['max_um']), ('2021-12', 20000))
        self.assertIn(example['source'], sea['sources'])

    def test_invalid_reference_fails_even_with_assertions_disabled(self):
        for v in ([0, 1, 'reported_range', 'A'], [5, 6, 'reported_mean', 'A'],
                  [1, 5, 'upper_bound', 'A'], [True, 6, 'reported_range', 'A'],
                  [1, 2, 'reported_range', 'B'], [None, float('nan'), 'upper_bound', 'A']):
            with self.assertRaises(ValueError):
                taxa.measurement(v, {'A': 'https://example.org/'}, 'sample')

    def test_new_taxon_does_not_inherit_an_older_reference_by_code(self):
        source = next(row for row in self.raw if row['code'] == 'C21')
        new = dict(source, scientific_name='Test taxon')
        row = dict(json.loads(taxa.ENGLISH.read_bytes())['C21'], name='Test taxon')
        self.assertNotIn('colony_length', taxa.catalogue([new], {'C21': row})['C21']['size'])
