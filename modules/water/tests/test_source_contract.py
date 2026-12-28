"""Offline regression checks; all network responses and caches are isolated."""
import copy
import os
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from modules.water import water


ROOT = Path(__file__).resolve().parents[1]
POINT = {"reservoir_id": "kinneret", "lat": 32.82, "lon": 35.59,
         "horizon_hours": 24, "as_of": "2026-12-27T18:00:00Z"}
SCENE = {"id": "test-scene", "properties": {"datetime": "2026-12-25T08:31:00Z"}}


class SourceContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.enterContext(patch.dict(os.environ, ALGADOC_CACHE_DIR=self.temp.name))
        self.enterContext(patch.object(water, "utcnow", return_value=POINT["as_of"]))
        self.enterContext(patch.object(water.requests, "get", side_effect=AssertionError("unexpected network")))

    def refresh(self, scenes, **kwargs):
        with patch.object(water, "search_scenes", return_value=scenes), \
                patch.object(water, "sample", **kwargs):
            return water.refresh_water(POINT)

    def test_search_failure_is_not_empty_selection(self):
        with patch.object(water, "search_scenes", side_effect=water.requests.Timeout), \
                patch.object(water, "sample") as sample:
            result = water.refresh_water(POINT)
        self.assertEqual(result["source_status"], "unavailable")
        self.assertEqual(result["observations"], [])
        self.assertEqual(result["errors"], [{"stage": "search", "code": "Timeout"}])
        self.assertNotIn("empty_reason", result)
        self.assertEqual(result["error"], "search_failed")
        self.assertIn("Earth Search could not", result["limitation"])
        sample.assert_not_called()

    def test_http_failure(self):
        with patch.object(water.requests, "get", side_effect=water.requests.ConnectionError):
            self.assertEqual(water.refresh_water(POINT)["source_status"], "unavailable")

    def test_invalid_search_payload(self):
        for payload in (None, {}, [None], [{"properties": {}}]):
            with self.subTest(payload=payload):
                self.assertEqual(self.refresh(payload)["source_status"], "unavailable")

    def test_empty_search(self):
        result = self.refresh([])
        self.assertEqual(result["source_status"], "available")
        self.assertEqual(result["empty_reason"], "no_scenes")
        self.assertEqual(result["errors"], [])

    def test_filtered_land(self):
        result = self.refresh([SCENE], return_value=None)
        self.assertEqual(result["source_status"], "available")
        self.assertEqual(result["empty_reason"], "filtered_out")
        self.assertEqual(result["observations"], [])
        self.assertEqual(result["errors"], [])

    def test_read_failure_is_not_filtered_land(self):
        result = self.refresh([SCENE], side_effect=OSError("test read failure"))
        self.assertEqual(result["source_status"], "degraded")
        self.assertEqual(result["empty_reason"], "read_errors")
        self.assertEqual(result["errors"][0]["stage"], "scene")

    def test_partial_read_failure_keeps_observation(self):
        other = {"id": "broken", "properties": {"datetime": "2026-12-26T08:00:00Z"}}
        observation = self.saved_observations()[0]
        result = self.refresh([other, SCENE], side_effect=[OSError(), observation])
        self.assertEqual(result["source_status"], "degraded")
        self.assertEqual(len(result["observations"]), 1)
        self.assertNotIn("empty_reason", result)

    def saved_observations(self):
        return copy.deepcopy(json.loads((ROOT / "history2.json").read_text("utf-8"))
                             ["water"]["observations"])

    def seed(self):
        water.init_cache()
        for obs in self.saved_observations():
            water.save_cached_scene(POINT, obs["scene_id"], obs)

    def test_clean_machine_archive_is_empty_and_offline(self):
        with patch.object(water.requests, "get", side_effect=AssertionError("network")):
            result = water.water(POINT)
        self.assertEqual(result["mode"], "archive")
        self.assertIsNone(result["available_at"])
        self.assertEqual(result["observations"], [])
        self.assertIn("момент оценки", result["limitation"])

    def test_archive_before_first_receipt(self):
        self.seed()
        result = water.water(dict(POINT, as_of="2026-12-27T09:00:00Z"))
        self.assertEqual(result["observations"], [])

    def test_archive_after_receipt_preserves_timestamps(self):
        self.seed()
        result = water.water(POINT)
        self.assertEqual(result["observations"], self.saved_observations())
        self.assertEqual(result["available_at"], "2026-12-27T17:23:43.629356Z")

    def test_archive_excludes_future_capture_and_old_capture(self):
        water.init_cache()
        for stamp in ("2026-12-28T00:00:00Z", "2026-10-01T00:00:00Z"):
            obs = dict(self.saved_observations()[0], observed_at=stamp, scene_id=stamp)
            water.save_cached_scene(POINT, stamp, obs)
        self.assertEqual(water.water(POINT)["observations"], [])

    def test_archive_separates_coordinates_and_id(self):
        self.seed()
        for changes in ({"lat": 32.83}, {"lon": 35.6}, {"reservoir_id": "other"}):
            with self.subTest(changes=changes):
                self.assertEqual(water.water(dict(POINT, **changes))["observations"], [])

    def test_cache_keeps_first_available_at(self):
        self.seed()
        original = self.saved_observations()[0]
        water.save_cached_scene(POINT, original["scene_id"],
                                dict(original, available_at="2026-12-28T00:00:00Z"))
        self.assertEqual(water.get_cached_scene(POINT, original["scene_id"])[1], original)

    def test_missing_historical_time_is_actionable(self):
        point = dict(POINT)
        del point["as_of"]
        with self.assertRaisesRegex(ValueError, "require as_of"):
            water.fetch(point, historical=True)

    def test_invalid_historical_time(self):
        for stamp in (None, "", 123, "bad", "2026-12-27T18:00:00"):
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                water.water(dict(POINT, as_of=stamp))

    def test_batch_cli_reports_entry_without_traceback(self):
        batch = Path(self.temp.name) / "invalid.json"
        batch.write_text(json.dumps([POINT, {}]))
        result = subprocess.run(
            [sys.executable, "-B", str(ROOT / "water.py"), str(batch),
             "--historical"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("input[1]", result.stderr)
        self.assertIn("require as_of", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_common_control_points_match_team(self):
        points = json.loads((ROOT / "checks.json").read_text("utf-8-sig"))
        self.assertEqual([(p["reservoir_id"], p["lat"], p["lon"], p["horizon_hours"])
                          for p in points],
                         [("erie", 42.21, -81.2, 6), ("land-check", 31.25, 34.8, 6)])
        responses = json.loads((ROOT / "checks_results.json").read_text("utf-8-sig"))
        self.assertEqual([r["request"]["reservoir_id"] for r in responses],
                         ["erie", "land-check"])
        self.assertEqual([len(r["water"]["observations"]) for r in responses], [2, 0])


    def test_read_error_plus_filtered_scene_preserves_error(self):
        second = dict(SCENE, id="broken")
        result = self.refresh([SCENE, second], side_effect=[None, OSError("private error text")])
        self.assertEqual(result["source_status"], "degraded")
        self.assertEqual(result["empty_reason"], "read_errors")
        self.assertEqual(result["error"], "read_failed")
        self.assertEqual(result["errors"], [{"stage":"scene", "code":"OSError", "scene_id":"broken"}])
        self.assertNotIn("private error text", json.dumps(result))

    def test_inconsistent_search_count(self):
        with patch.object(water.requests, "get") as get:
            get.return_value.json.return_value = {"features": [], "numberMatched": 4}
            result = water.refresh_water(POINT)
        self.assertEqual(result["source_status"], "unavailable")
        self.assertNotIn("empty_reason", result)

    def test_bad_ids_are_rejected_before_sqlite(self):
        with patch.object(water, "get_cached_scene") as lookup:
            for value in (None, 42, [], {}, "", "  "):
                with self.subTest(value=value):
                    result = self.refresh([dict(SCENE, id=value)])
                    self.assertEqual(result["empty_reason"], "read_errors")
                    self.assertNotIn("scene_id", result["errors"][0])
            lookup.assert_not_called()

    def test_null_assets_keep_valid_other_scene(self):
        self.seed()
        observation = self.saved_observations()[1]
        cached = {"id": observation["scene_id"], "properties": {"datetime": observation["observed_at"]}}
        with patch.object(water, "search_scenes", return_value=[dict(SCENE, assets=None), cached]):
            result = water.refresh_water(POINT)
        self.assertEqual(result["observations"], [observation])
        self.assertEqual(result["source_status"], "degraded")
        self.assertEqual(result["errors"][0]["scene_id"], SCENE["id"])
        self.assertNotIn("empty_reason", result)
        self.assertNotIn("error", result)

    def test_invalid_dates_cannot_enter_the_cache(self):
        with patch.object(water, "get_cached_scene") as lookup:
            for stamp in ("bad", "2026-12-26T12:00:00", "2026-12-27T16:00:00-04:00",
                          "2026-12-27T18:00:00.000001Z", "2026-10-01T00:00:00Z"):
                with self.subTest(stamp=stamp):
                    result = self.refresh([dict(SCENE, properties={"datetime": stamp})])
                    self.assertEqual(result["source_status"], "unavailable")
                    self.assertNotIn("empty_reason", result)
            lookup.assert_not_called()

    def test_sort_and_deduplicate_utc_dates(self):
        stamps = ["2026-12-27T00:01:00+02:00", "2026-12-26T23:00:00Z",
                  "2026-12-25T23:00:00+02:00"]
        scenes = [{"id":str(i), "properties":{"datetime":t}} for i,t in enumerate(stamps)]
        def read(scene, *_):
            return dict(self.saved_observations()[0], scene_id=scene["id"],
                        observed_at=scene["properties"]["datetime"])
        result = self.refresh(scenes, side_effect=read)
        self.assertEqual([r["observed_at"] for r in result["observations"]],
                         ["2026-12-26T23:00:00Z", "2026-12-25T21:00:00Z"])
        self.assertEqual(result["source_status"], "available")
        self.assertNotIn("empty_reason", result)
        self.assertEqual(result["errors"], [])

    def test_archive_batch_does_not_use_network(self):
        batch = json.loads((ROOT / "requests.archive.json").read_text())
        self.assertEqual(len(batch), 8)
        for request in batch:
            result = water.fetch(request, historical=True)
            self.assertEqual(result["request"], request)
            self.assertEqual(result["water"]["observations"], [])
            self.assertIsNone(result["water"]["available_at"])

    def test_examples_have_original_modes_and_source_states(self):
        def read(name):
            return json.loads((ROOT / "examples" / name).read_text())
        live = read("water_live_checks.json")
        self.assertEqual([r["water"]["source_status"] for r in live], ["available", "available"])
        self.assertEqual([len(r["water"]["observations"]) for r in live], [2, 0])
        self.assertEqual(live[1]["water"]["empty_reason"], "filtered_out")
        for name, status in [("water_source_unavailable.json", "unavailable"),
                             ("water_valid_empty.json", "available")]:
            block = read(name)["water"]
            self.assertEqual((block["mode"], block["source_status"]), ("simulation", status))


if __name__ == "__main__":
    unittest.main()
