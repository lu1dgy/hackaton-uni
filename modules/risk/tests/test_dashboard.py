import json
import unittest
from modules.risk.dashboard import catalog, evaluate, HERE


class DashboardTests(unittest.TestCase):
    def test_catalog(self):
        rows = catalog()
        self.assertEqual(len(rows), 13)
        for row in rows:
            self.assertNotIn("risk", row["inputs"])
            self.assertEqual(row["risk"], evaluate(row["inputs"])["risk"])
        json.dumps(rows, allow_nan=False)

    def test_no_water(self):
        inputs = catalog()[0]["inputs"]
        result = evaluate(dict(inputs, water=None))
        self.assertEqual(result["risk"]["status"], "unknown")
        self.assertEqual(result["diagnostics"]["data_quality"]["level"], "low")

    def test_reset(self):
        first = catalog()[0]
        changed = evaluate(first["inputs"], {"quality_fresh_hours": 1})
        self.assertEqual(changed["diagnostics"]["data_quality"]["level"], "medium")
        self.assertEqual(evaluate(first["inputs"])["diagnostics"], first["diagnostics"])

    def test_reject_invalid(self):
        for change in ({"max_observation_age_hours": -3}, {"ndci_level": None}, {"actions": 0}):
            with self.assertRaises(ValueError):
                evaluate(catalog()[0]["inputs"], change)
        with self.assertRaises(ValueError):
            evaluate([])

    def test_assets(self):
        for asset in ("index.html", "app.js", "style.css"):
            self.assertTrue((HERE / "panel" / asset).is_file())
