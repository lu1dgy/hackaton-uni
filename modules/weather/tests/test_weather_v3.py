"""V3 acceptance: real point identities, simulated transport failures and clock."""
import json
from datetime import timedelta
from pathlib import Path

from modules.weather.tests import test_weather as base
from modules.weather.tests.test_weather import NOW
from modules.weather.models import isoformat_z, select_forecast

BIWA = {"reservoir_id": "hydrolakes-1381", "lat": 35.3, "lon": 136.1}
KINNERET = {"reservoir_id": "kinneret", "lat": 32.82, "lon": 35.59}


# Reuse setup and contract assertions without inheriting the original test cases.
import unittest


class V3Tests(unittest.TestCase):
    setUp = base.ContractTests.setUp
    q = base.ContractTests.q
    get = base.ContractTests.get
    assert_contract = base.ContractTests.assert_contract

    def test_cold_outage_and_recovery(self):
        self.http.fail = True
        failure = self.get(**BIWA)
        self.assert_contract(failure, 0)
        self.assertEqual(failure["weather"]["mode"], "live")
        self.assertIn("недоступен", failure["weather"]["limitation"])
        self.assertFalse(list(Path(self.temp.name).rglob("*.json")))
        self.http.fail = False
        self.clock.advance(1)
        recovered = self.get(**BIWA)
        self.assert_contract(recovered, 24)
        self.assertEqual(recovered["weather"]["mode"], "live")
        self.assertGreater(recovered["weather"]["available_at"], failure["weather"]["available_at"])
        self.assertEqual(len(self.http.calls), 2)

    def test_two_lakes_outage_after_30_minutes_and_recovery(self):
        self.clock.now = NOW.replace(minute=41)
        a = self.get(**BIWA)
        b = self.get(**KINNERET)
        self.clock.advance(1800)
        self.http.fail = True
        for point, old in ((BIWA, a), (KINNERET, b), (BIWA, a)):
            with self.subTest(point=point["reservoir_id"]):
                fallback = self.get(**point)
                self.assert_contract(fallback, 23)
                w = fallback["weather"]
                self.assertEqual(w["mode"], "archive")
                self.assertEqual(w["available_at"], old["weather"]["available_at"])
                self.assertEqual(w["forecast"], old["weather"]["forecast"][1:])
                self.assertIn("1800", w["limitation"])
                self.assertIn("недоступен", w["limitation"])
                self.assertEqual(self.storage.latest(self.q(**point), self.clock()), old)
        self.assertEqual(len(list(Path(self.temp.name).rglob("*.json"))), 2)

        self.http.fail = False
        self.clock.advance(1)
        # Make fresh data distinguishable from stored forecasts beyond timestamps.
        self.http.modify = lambda p: p["hourly"]["temperature_2m"].__setitem__(1, -7.5)
        fresh_a = self.get(**BIWA)
        self.http.modify = lambda p: p["hourly"]["temperature_2m"].__setitem__(1, 22.5)
        fresh_b = self.get(**KINNERET)
        again_a = self.get(**BIWA)
        for point, fresh, old, marker in ((BIWA, fresh_a, a, -7.5), (KINNERET, fresh_b, b, 22.5)):
            self.assert_contract(fresh, 24)
            self.assertEqual(fresh["weather"]["mode"], "live")
            self.assertGreater(fresh["weather"]["available_at"], old["weather"]["available_at"])
            self.assertEqual(fresh["weather"]["forecast"][0]["air_temp_c"], marker)
            self.assertEqual(self.storage.latest(self.q(**point), self.clock()), fresh)
        self.assertEqual(again_a["weather"]["forecast"], fresh_a["weather"]["forecast"])
        self.assertEqual(len(self.http.calls), 7)
        self.assertEqual(len(list(Path(self.temp.name).rglob("*.json"))), 4)
        self.assertEqual([(x["latitude"], x["longitude"]) for x in self.http.calls],
                         [("35.3", "136.1"), ("32.82", "35.59"), ("35.3", "136.1"),
                          ("32.82", "35.59"), ("35.3", "136.1"), ("35.3", "136.1"),
                          ("32.82", "35.59")])

    def test_other_lake_cache_does_not_rescue_cold_point(self):
        self.get(**BIWA)
        self.http.fail = True
        result = self.get(**KINNERET)
        self.assert_contract(result, 0)
        self.assertEqual(result["weather"]["mode"], "live")
        self.assertIsNone(self.storage.latest(self.q(**KINNERET), self.clock()))

    def test_fresh_cache_does_not_claim_network_was_checked(self):
        old = self.get(**BIWA)
        self.clock.advance(60)
        self.http.fail = True
        result = self.get(**BIWA)
        self.assert_contract(result, 24)
        self.assertEqual(result["weather"]["available_at"], old["weather"]["available_at"])
        self.assertIn("Свежий кэш", result["weather"]["limitation"])
        self.assertEqual(len(self.http.calls), 1)

    def test_hour_crossing_during_water_search_refreshes(self):
        self.clock.now = NOW.replace(minute=59, second=55)
        first = self.get(**BIWA)
        self.clock.advance(10)  # Simulated water search, not a real Sentinel request.
        final_cutoff = self.clock()
        self.assertEqual(len(select_forecast(first["weather"]["forecast"], final_cutoff, 24)), 23)
        refreshed = self.get(**BIWA)
        self.assert_contract(refreshed, 24)
        self.assertEqual(refreshed["weather"]["forecast"][0]["for_time"], "2026-12-27T18:00:00Z")
        self.assertGreater(refreshed["weather"]["available_at"], first["weather"]["available_at"])
        self.assertEqual(len(self.http.calls), 2)

    def test_hour_crossing_during_water_search_with_outage(self):
        self.clock.now = NOW.replace(minute=59, second=55)
        first = self.get(**BIWA)
        self.clock.advance(10)
        self.http.fail = True
        retry = self.get(**BIWA)
        self.assert_contract(retry, 23)
        self.assertEqual(retry["weather"]["mode"], "archive")
        self.assertEqual(retry["weather"]["available_at"], first["weather"]["available_at"])
        self.assertEqual(retry["weather"]["forecast"], first["weather"]["forecast"][1:])
        self.assertEqual(len(self.http.calls), 2)
        # Immediate recovery retries because cached horizon remains incomplete.
        self.http.fail = False
        self.clock.advance(1)
        recovery = self.get(**BIWA)
        self.assert_contract(recovery, 24)
        self.assertEqual(recovery["weather"]["mode"], "live")
        self.assertEqual(len(self.http.calls), 3)

    def test_ilya_fixture_contract(self):
        path = Path(__file__).resolve().parents[1] / "examples" / "weather_v3_ilya"
        examples = [json.loads((path / f"{name}.json").read_text()) for name in ("full", "missing", "outage")]
        full, missing, outage = examples
        self.assertEqual(full["request"], missing["request"])
        self.assertEqual(full["request"], outage["request"])
        self.assertEqual(full["water"], missing["water"])
        self.assertEqual(full["water"], outage["water"])
        self.assert_contract(full, 24)
        # A real gap is not a made-up zero or replacement row.
        self.assertEqual(len(missing["weather"]["forecast"]), 23)
        self.assertIsNone(missing["weather"]["forecast"][0]["wind_m_s"])
        self.assertNotIn(full["weather"]["forecast"][1]["for_time"],
                         [r["for_time"] for r in missing["weather"]["forecast"]])
        self.assert_contract(outage, 0)
        self.assertIn("недоступен", outage["weather"]["limitation"])
