import json
import unittest
from pathlib import Path

from modules.risk.engine import analyze, load_settings


class QualityTests(unittest.TestCase):
    def setUp(self):
        tasks = Path(__file__).resolve().parents[3] / "tasks"
        self.row = json.loads((tasks / "real.json").read_text(encoding="utf-8"))[0]
        self.rows = self.row["weather"]["forecast"]
        self.obs = self.row["water"]["observations"]
        self.cfg = load_settings()

    def quality(self):
        return analyze(**self.row, settings=self.cfg)[1]["data_quality"]

    def test_full(self):
        q = self.quality()
        self.assertEqual((q["level"], q["water_observations"], q["weather_coverage"]),
                         ("high", 2, 100))
        self.assertFalse(q["limitations"])

    def test_partial_weather(self):
        self.rows[0]["precip_mm"] = 0
        self.rows[1].update(precip_mm=None, air_temp_c=None)
        q = self.quality()
        self.assertEqual(q["level"], "medium")
        self.assertEqual(q["weather_coverage"], 95.83)
        self.assertEqual(q["missing_hours"], {"precip_mm": 1, "air_temp_c": 1})

    def test_two_field_provider(self):
        before = analyze(**self.row)[0]["status"]
        for row in self.rows:
            del row["precip_mm"], row["shortwave_w_m2"]
        q = self.quality()
        self.assertEqual(q["level"], "low")
        self.assertEqual(q["weather_coverage"], 0)
        self.assertEqual(q["weather_field_coverage"]["wind_m_s"], 100)
        self.assertEqual(analyze(**self.row)[0]["status"], before)

    def test_one_picture(self):
        self.obs.pop()
        self.assertEqual(self.quality()["level"], "medium")

    def test_freshness_independent_of_risk(self):
        before = analyze(**self.row)[0]
        self.cfg["quality_fresh_hours"] = 12
        self.assertEqual(self.quality()["level"], "medium")
        self.assertEqual(analyze(**self.row, settings=self.cfg)[0], before)

    def test_future_weather(self):
        self.row["weather"]["available_at"] = "2030-01-01T00:00:00Z"
        self.assertEqual(self.quality()["level"], "low")
        self.assertEqual(self.quality()["weather_coverage"], 0)

    def test_absent_water(self):
        self.row["water"] = None
        q = self.quality()
        self.assertEqual(q["level"], "low")
        self.assertIsNone(q["latest_usable_age_hours"])
        self.assertEqual(q["weather_coverage"], 100)

    def test_rejected_pixels(self):
        for obs in self.obs:
            obs["valid_pixels"] = 1
        self.assertEqual(self.quality()["water_observations"], 0)
