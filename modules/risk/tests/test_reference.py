import json
import unittest
from modules.risk.dashboard import ROOT, evaluate
from modules.risk.operator_checks import load_catalog


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.row = json.loads((ROOT / "examples/AlgaDoc-C01.json").read_text(encoding="utf8"))

    def test_code(self):
        view = evaluate(self.row)
        checks = view["operator_checks"]
        self.assertEqual(view["risk"]["mode"], "simulation")
        self.assertEqual(checks["species"]["reference"]["scientific_name"], "Microcystis aeruginosa")
        self.assertEqual(checks["toxins"]["status"], "missing")
        self.assertEqual(checks["filter"]["status"], "unknown")

    def test_all_keys(self):
        rows = load_catalog()
        self.assertEqual(len(rows), 89)
        for ref in rows:
            self.row["operator"]["samples"][0].update(taxon_id=ref["taxon_id"],
                                                      original_name=ref["scientific_name"])
            self.assertEqual(evaluate(self.row)["operator_checks"]["species"]["reference"], ref)
            self.row["operator"]["samples"][0]["taxon_id"] = ref["legacy_id"]
            self.assertEqual(evaluate(self.row)["operator_checks"]["species"]["reference"], ref)

    def test_updated_dimensions(self):
        ref = evaluate(self.row)["operator_checks"]["species"]["reference"]
        self.assertEqual((ref["cell_diameter_min_um"], ref["cell_diameter_max_um"]), (2, 5))
        self.assertEqual(ref["colony_diameter_um"], "100–1000")
        self.assertIsNone(ref["filament_length_min_um"])
        self.assertNotIn("filament_length_um", ref)
        self.assertIn(ref["cell_diameter_source_id"], ref["source_urls"])
        self.assertEqual(ref["filter_evidence"], "morphology_inference")

    def test_approximation_preserved(self):
        ref = next(r for r in load_catalog() if r["code"] == "C02")
        self.assertEqual(ref["colony_diameter_um"], "≈50–200")

    def test_explicit_empty_catalog(self):
        self.row["operator"]["catalog"] = []
        self.assertIsNone(evaluate(self.row)["operator_checks"]["species"]["reference"])

    def test_catalog_alone(self):
        self.row["operator"]["samples"] = []
        self.assertEqual(evaluate(self.row)["operator_checks"]["species"]["status"], "unknown")
