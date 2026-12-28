import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import requests

from modules.water import water as satellite
from modules.water.provider import water


ROOT = Path(__file__).resolve().parents[1]
POINT = json.loads((ROOT / "request.json").read_text(encoding="utf-8"))
SAMPLES = json.loads((ROOT / "history2.json").read_text(encoding="utf-8"))["water"]["observations"]
SCENES = [{"id": s["scene_id"], "properties": {"datetime": s["observed_at"]}} for s in SAMPLES]


class WaterTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.cache = Path(directory) / "nested"
        self.enterContext(patch.dict(os.environ, ALGADOC_CACHE_DIR=str(self.cache)))
        self.enterContext(patch.object(satellite, "utcnow", return_value=POINT["as_of"]))
        self.search = self.enterContext(patch.object(satellite, "search_scenes", return_value=SCENES))

    def test_unavailable_catalogue_and_empty_catalogue(self):
        self.search.side_effect = requests.Timeout()
        failed = water(POINT)
        self.assertEqual(failed["error"], "search_failed")
        self.assertEqual(failed["observations"], [])
        self.search.side_effect = None
        self.search.return_value = []
        empty = water(POINT)
        self.assertNotIn("error", empty)
        self.assertEqual(empty["observations"], [])
        self.assertTrue(empty["limitation"])

    def test_read_failure_is_distinct_from_rejected_water_pixels(self):
        with patch.object(satellite, "sample", side_effect=OSError()):
            self.assertEqual(water(POINT)["error"], "read_failed")
        with patch.object(satellite, "sample", return_value=None):
            rejected = water(POINT)
        self.assertNotIn("error", rejected)
        self.assertEqual(rejected["observations"], [])
        self.assertIn("No usable water", rejected["limitation"])

    def test_partial_response_preserves_the_usable_observation(self):
        with patch.object(satellite, "sample", side_effect=[OSError(), SAMPLES[1].copy()]):
            block = water(POINT)
        self.assertEqual(block["mode"], "live")
        self.assertEqual(len(block["observations"]), 1)
        self.assertNotIn("error", block)
        self.assertIn("could not be read", block["limitation"])

    def test_live_cache_reuses_results_only_at_the_same_point(self):
        with patch.object(satellite, "sample", side_effect=[s.copy() for s in SAMPLES] + [None, None]) as sample:
            a = water(POINT)
            b = water({**POINT, "lat": POINT["lat"] + 0.01})
            again = water(POINT)
        self.assertTrue((self.cache / "water_cache.sqlite3").is_file())
        self.assertEqual(len(a["observations"]), 2)
        self.assertEqual(a["observations"], again["observations"])
        self.assertEqual(b["observations"], [])
        self.assertEqual(sample.call_count, 4)

    def test_archive_uses_only_previously_available_samples(self):
        with self.assertRaisesRegex(ValueError, "as_of"):
            satellite.water({})
        self.assertEqual(satellite.water(POINT)["observations"], [])
        for obs in SAMPLES:
            satellite.save_cached_scene(POINT, obs["scene_id"], obs)
        for name in ("history.json", "history2.json"):
            fixture = json.loads((ROOT / name).read_text(encoding="utf-8"))
            self.assertEqual(satellite.fetch(fixture["request"], historical=True), fixture)
        self.search.assert_not_called()

    def test_ndci_needs_twenty_valid_pixels(self):
        for count in (19, 20):
            red = np.full((5, 5), 0.2)
            red.flat[count:] = np.nan
            with patch.object(satellite, "get_water_area", return_value=(None, None)), \
                 patch.object(satellite, "read_band", side_effect=[red, np.full((5, 5), 0.3)]):
                obs = satellite.sample(SCENES[0], POINT["lon"], POINT["lat"])
            if count == 19:
                self.assertIsNone(obs)
            else:
                self.assertEqual((obs["valid_pixels"], obs["value"], obs["unit"]), (20, 0.2, "1"))
