import json
import unittest
from modules.risk.dashboard import ROOT, evaluate
from modules.risk.operator_demo import examples
from modules.risk import assessment


class OperatorTests(unittest.TestCase):
    def setUp(self):
        self.cases = list(examples())
        self.inputs = self.cases[2]["inputs"]
        self.op = self.inputs["operator"]

    def checks(self):
        return evaluate(self.inputs)["operator_checks"]

    def test_handoff(self):
        self.assertEqual(self.cases, json.loads((ROOT / "AlgaDoc-checks.json").read_text(encoding="utf8")))
        for case in self.cases:
            row = case["inputs"]
            original = assessment(row["request"], row["weather"], row["water"])
            self.assertEqual(original, {k: case["output"][k] for k in original})

    def test_catalog_is_not_sample(self):
        first = self.cases[0]["output"]
        self.assertEqual(first["risk"]["status"], "priority")
        self.assertEqual([v["status"] for v in first["operator_checks"].values()],
                         ["unknown", "missing", "unknown"])

    def test_routine_detection(self):
        result = self.cases[1]["output"]
        self.assertEqual(result["risk"]["status"], "routine")
        self.assertEqual(result["operator_checks"]["toxins"]["lab"]["value"], 0.3)

    def test_timer(self):
        checks = self.checks()
        self.assertEqual(checks["species"]["reference"]["cell_diameter_um"], "4-6")
        self.assertEqual(checks["toxins"]["status"], "below_lod")
        self.assertEqual(checks["filter"]["pressure_washes_per_1000m3"], 0)
        self.assertEqual(checks["filter"]["status"], "logged")

    def test_routine_inspect(self):
        out = self.cases[3]["output"]
        self.assertEqual(out["risk"]["status"], "routine")
        f = out["operator_checks"]["filter"]
        self.assertEqual((f["status"], f["pressure_drop"], f["normal_drop"],
                          f["pressure_washes_per_1000m3"]), ("inspect", 0.8, 0.2, 2))

    def test_scope(self):
        for change in [dict(site_id="B"), dict(reservoir_id="B"),
                       dict(available_at="2026-12-28T00:00:00Z"),
                       dict(observed_at="2026-12-28T00:00:00Z")]:
            for key in ("samples", "lab_results", "filter_log"):
                rows = self.op[key]
                before = self.checks()
                rows.insert(0, dict(rows[-1], source="other", **change))
                self.assertEqual(before, self.checks())
                rows.pop(0)

    def test_node(self):
        self.inputs["request"]["filter_id"] = "F2"
        self.assertEqual(self.checks()["filter"]["status"], "unknown")

    def test_baseline(self):
        for change in [dict(unit="Pa"), dict(flow_m3h=30), dict(filter_id="F2")]:
            original = self.op["filter_log"][0]
            self.op["filter_log"][0] = dict(original, **change)
            self.assertIsNone(self.checks()["filter"]["normal_drop"])
            self.op["filter_log"][0] = original

    def test_no_volume(self):
        for volume in (None, 0, -1):
            self.op["filter_log"][-1]["volume_m3"] = volume
            self.assertIsNone(self.checks()["filter"]["pressure_washes_per_1000m3"])

    def test_fraction_and_validity(self):
        labs = self.op["lab_results"]
        labs.append(dict(labs[0], fraction="total", valid_until=None))
        labs.append(dict(labs[0], analyte="B", valid_until="2026-12-27T08:30:00Z"))
        self.assertEqual([r["validity"] for r in self.checks()["toxins"]["results"]],
                         ["current", "dated", "expired"])
