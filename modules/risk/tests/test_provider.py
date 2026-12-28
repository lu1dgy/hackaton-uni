import json
import unittest
from copy import deepcopy
from pathlib import Path

from modules.risk.engine import analyze
from modules.risk.provider import risk


TASKS = Path(__file__).resolve().parents[3] / "tasks"


def cases(name):
    return json.loads((TASKS / name).read_text(encoding="utf-8"))


class ProviderTests(unittest.TestCase):
    def test_all_examples_preserve_decision_and_quality(self):
        for entry in cases("real.json") + cases("checks.json") + cases("demo.json"):
            inputs = {k: entry[k] for k in ("request", "weather", "water")}
            with self.subTest(site=entry["request"]["reservoir_id"], case=entry.get("scenario")):
                initial = deepcopy(inputs)
                original, details = analyze(**inputs)
                card = risk(**inputs)
                self.assertEqual(inputs, initial)
                self.assertEqual(set(card), set(original) | {"data_quality", "summary"})
                self.assertTrue(card["summary"])
                for field in ("status", "action_id", "mode", "valid_until"):
                    self.assertEqual(card[field], original[field])
                self.assertEqual(card["data_quality"], details["data_quality"])
                self.assertTrue(card["reasons"])
                for line in [*card["reasons"], card["limitation"]]:
                    self.assertTrue(line)
                    self.assertNotRegex(line, "[А-Яа-яЁё]")
                json.dumps(card, allow_nan=False)

    def test_growth_is_an_interval_difference(self):
        entry = next(r for r in cases("real.json") if r["request"]["reservoir_id"] == "baikal")
        entry["water"]["mode"] = "archive"
        card = risk(**entry)
        self.assertEqual((card["status"], card["mode"]), ("watch", "archive"))
        message = " ".join(card["reasons"])
        for key in ("unitless", "-0.01856", "-0.14156", "+0.12300", "2026-12-24", "2026-12-27"):
            self.assertIn(key, message)

    def test_expiry_and_source_failure_are_distinct(self):
        entry = next(r for r in cases("real.json") if r["request"]["reservoir_id"] == "garda")
        card = risk(**entry)
        self.assertEqual(card["status"], "unknown")
        self.assertIn("too old", card["reasons"][0])
        self.assertIn("240 h", card["limitation"])
        entry["water"]["observations"] = []
        for error, reason in ((None, "no usable"), ("search_failed", "search failed"),
                              ("read_failed", "could not be read")):
            entry["water"]["error"] = error
            card = risk(**entry)
            self.assertIn(reason, card["reasons"][0])
            self.assertEqual(card["valid_until"], entry["request"]["as_of"])

    def test_future_water_and_subsecond_cutoff(self):
        entry = cases("real.json")[0]
        entry["request"]["as_of"] = "2026-12-27T16:18:56.500Z"
        entry["water"]["available_at"] = "2026-12-27T16:18:56.500001Z"
        card = risk(**entry)
        self.assertEqual(card["status"], "unknown")
        self.assertEqual(card["valid_until"], entry["request"]["as_of"])
        self.assertIn("unavailable", card["reasons"][0])
        entry["request"]["as_of"] = entry["water"]["available_at"]
        self.assertEqual(risk(**entry)["status"], "routine")

    def test_single_image_and_partial_weather(self):
        entry = cases("real.json")[0]
        entry["water"]["observations"].pop()
        entry["weather"]["forecast"][0]["precip_mm"] = None
        card = risk(**entry)
        self.assertEqual(card["status"], "unknown")
        self.assertIn("second usable image", card["reasons"][-1])
        self.assertIn("23 of 24", card["limitation"])
        self.assertEqual(card["data_quality"]["weather_coverage"], 95.83)

    def test_rejected_pixels_and_missing_blocks(self):
        entry = cases("real.json")[0]
        for item in entry["water"]["observations"]:
            item["valid_pixels"] = 19
        card = risk(**entry)
        self.assertIn("20 of 25", card["limitation"])
        self.assertEqual(card["status"], "unknown")
        missing = risk(entry["request"], None, None)
        self.assertEqual(missing["status"], "unknown")
        self.assertEqual(missing["data_quality"]["level"], "low")

    def test_v3_diagnostics_reach_the_globe(self):
        for site, why in [("garda", "too old"), ("land-check-team-v3", "45 days")]:
            fixture = Path(__file__).resolve().parents[1] / "examples" / f"AlgaDoc-{site}.json"
            row = json.loads(fixture.read_text(encoding="utf-8"))
            card = risk(row["request"], row["weather"], row["water"])
            self.assertEqual(card["status"], "unknown")
            self.assertEqual(card["data_quality"]["level"], "low")
            self.assertIn(why, card["summary"])
        entry = cases("real.json")[0]
        obs = entry["water"]["observations"]
        obs[1]["observed_at"] = obs[0]["observed_at"]
        self.assertIn("same UTC day", risk(**entry)["summary"])
        for item in obs:
            item["valid_pixels"] = 18
        self.assertIn("18 of 25", risk(**entry)["summary"])
