import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from modules.risk import calculate_risk
from modules.risk.engine import analyze, load_settings
from modules.risk.main import process

TASKS = Path(__file__).resolve().parents[3] / "tasks"


def read(name):
    return json.loads((TASKS / name).read_text(encoding="utf-8"))


class RiskTests(unittest.TestCase):
    def setUp(self):
        row = read("real.json")[0]
        self.r, self.w, self.a = row["request"], row["weather"], row["water"]

    def run_case(self, **kwargs):
        return analyze(self.r, self.w, self.a, **kwargs)

    def test_demo(self):
        for row, expected in zip(read("demo.json"), ["routine", "watch", "unknown"], strict=True):
            risk = calculate_risk(row["request"], row["weather"], row["water"], archive=True)
            self.assertEqual(risk["mode"], "simulation")
            self.assertEqual(risk["status"], expected)
            self.assertEqual(set(risk), set(row["risk"]))

    def test_all_archive(self):
        for row in read("real.json") + read("checks.json"):
            risk, audit = analyze(**row, archive=True)
            self.assertEqual(risk["mode"], "archive")
            self.assertEqual(audit["weather"]["complete_hours"], row["request"]["horizon_hours"])
            self.assertIn(risk["status"], ("unknown", "routine", "watch", "priority"))
            if row["request"]["reservoir_id"] == "land-check":
                self.assertEqual(risk["status"], "unknown")
                self.assertIsNone(audit["review_needed"])

    def test_id(self):
        initial = self.run_case()
        self.r["reservoir_id"] = "new-id"
        self.assertEqual(self.run_case(), initial)

    def test_missing_water(self):
        self.a = None
        risk, audit = self.run_case()
        self.assertEqual(risk["action_id"], "refresh_data")
        self.assertEqual(audit["weather"]["complete_hours"], 24)

    def test_future_block(self):
        self.a["available_at"] = "2030-01-01T00:00:00Z"
        self.assertEqual(self.run_case()[1]["water"], [])

    def test_future_observations(self):
        one, two = self.a["observations"]
        one["observed_at"] = "2030-01-01T00:00:00Z"
        two["available_at"] = "2030-01-01T00:00:00Z"
        self.assertEqual(self.run_case()[1]["water"], [])

    def test_equal_availability(self):
        self.a["available_at"] = self.r["as_of"]
        self.assertEqual(len(self.run_case()[1]["water"]), 2)

    def test_quality(self):
        one, two = self.a["observations"]
        one["valid_pixels"] = 19
        two["unit"] = "mg"
        risk, info = self.run_case()
        self.assertFalse(info["water"])
        self.assertIn("19 из 25", risk["reasons"][0])
        self.assertIn("минимум 20", risk["reasons"][0])
        self.assertIn("единица измерения", risk["reasons"][1])

    def test_zero_and_missing(self):
        one, two = self.a["observations"]
        one["value"], two["value"] = 0, None
        self.assertEqual([x["value"] for x in self.run_case()[1]["water"]], [0])

    def test_freshness_setting(self):
        cfg = load_settings()
        cfg["max_observation_age_hours"] = 1
        self.assertFalse(self.run_case(settings=cfg)[1]["water"])

    def test_short_horizon(self):
        self.r["horizon_hours"] = 6
        self.w["forecast"][0]["precip_mm"] = None
        self.w["forecast"].append(self.w["forecast"][1])
        self.assertEqual(self.run_case()[1]["weather"]["complete_hours"], 5)

    def test_future_issue(self):
        self.w["issued_at"] = "2030-01-01T00:00:00Z"
        self.assertEqual(self.run_case()[1]["weather"]["hours"], 0)

    def test_same_date(self):
        one, two = self.a["observations"]
        two["observed_at"] = one["observed_at"]
        self.assertEqual(len(self.run_case()[1]["water"]), 1)

    def test_invalid_coordinates(self):
        self.r["lat"] = 91
        with self.assertRaises(ValueError):
            self.run_case()

    def test_ignore_labels(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "input.json"
            row = read("demo.json")[0]
            row.update(scenario="alert", risk={"status": "priority"})
            path.write_text(json.dumps(row), encoding="utf-8")
            process(path, path.parent)
            result = json.loads((path.parent / "input_results.json").read_text(encoding="utf-8"))
            self.assertEqual(result[0]["risk"]["status"], "routine")
