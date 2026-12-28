"""Offline tests of the AlgaDoc globe, real providers and isolated caches."""
import json
import os
import subprocess
import unittest
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event
from unittest.mock import Mock, patch
from urllib.parse import urlencode

from design.globe import observations as api
from design.globe.storage import Store
from modules.water import water as satellite
from modules.water.provider import water
from modules.weather.models import WeatherProviderError
from modules.weather.provider import weather
from modules.weather.storage import JsonWeatherStorage


NOW = datetime.fromisoformat("2026-12-27T16:40:00.123456Z")
STAMP = NOW.isoformat().replace("+00:00", "Z")


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW.astimezone(tz)


class ObservationTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory(prefix="AlgaDoc-test-")))
        overrides = {f"ALGADOC_{k.upper()}_PROVIDER": "" for k in api.TIMEOUT}
        self.enterContext(patch.dict(os.environ, ALGADOC_CACHE_DIR=str(root), **overrides))
        self.enterContext(patch.multiple(api, STORE=Store(root), CACHE=OrderedDict(),
                                         PENDING={}, datetime=Clock))
        self.enterContext(patch("time.time", return_value=NOW.timestamp()))
        self.data = json.loads((api.PROJECT / "tasks/real.json").read_text(encoding="utf-8"))[0]
        req = self.data["request"]
        self.query = urlencode({key: req[key] for key in ("lat", "lon", "reservoir_id")})
        self.enterContext(patch("modules.weather.service.WeatherService._now", return_value=NOW))
        self.forecast = self.enterContext(patch(
            "modules.weather.service.OpenMeteoProvider.get_forecast",
            return_value=dict(self.data["weather"], available_at=STAMP)))
        self.enterContext(patch.object(satellite, "utcnow", return_value=STAMP))
        self.search = self.enterContext(patch.object(satellite, "search_scenes", return_value=[]))
        self.enterContext(patch.object(satellite, "sample", side_effect=AssertionError("Offline")))
        satellite.init_cache()
        for row in self.data["water"]["observations"]:
            scene = dict(id=row["scene_id"], properties={"datetime": row["observed_at"]})
            self.search.return_value.append(scene)
            satellite.save_cached_scene(req, row["scene_id"], dict(row, available_at=STAMP))

        # Keep network-facing adapters in process to substitute only their upstreams.
        # The risk child process imports its provider exactly as on the server.
        invoke = api.invoke
        sources = {"weather": weather, "water": water}
        self.override = {}

        def offline(kind, payload):
            result = invoke(kind, payload) if kind == "risk" else sources[kind](payload)
            return dict(result, **self.override.get(kind, {}))

        self.enterContext(patch.object(api, "invoke", offline))

    def test_live_and_cache(self):
        for _ in range(2):
            code, card = api.lookup("risk", self.query)
            self.assertEqual(code, 200, card)
            self.assertEqual((card["mode"], card["status"]), ("live", "routine"))
            self.assertEqual(card["data_quality"]["weather_coverage"], 100)
            self.assertNotIn("recheck_at", card)
        self.forecast.assert_called_once()
        self.search.assert_called_once()
        self.assertEqual(len(api.lookup("history", self.query)[1]["observations"]), 2)
        self.assertTrue((api.STORE.path.parent / "weather").is_dir())
        self.assertEqual(satellite.cache_path().parent, api.STORE.path.parent)

    def test_assessment_snapshot_has_exact_inputs_and_leaves_legacy_response_unchanged(self):
        code, card = api.lookup("risk", self.query, include_inputs=True)
        self.assertEqual(code, 200, card)
        for kind in ("water", "weather"):
            block = card["inputs"][kind]
            self.assertEqual(card["input_times"][kind], block["available_at"])
            self.assertEqual(block, api.lookup(kind, self.query)[1])
            for field in ("lat", "lon", "reservoir_id"):
                self.assertEqual(card[field], block[field])
        self.assertNotIn("inputs", api.lookup("risk", self.query)[1])
        self.search.assert_called_once()
        self.forecast.assert_called_once()

    def test_snapshot_keeps_valid_water_when_weather_is_unavailable(self):
        self.forecast.side_effect = WeatherProviderError("Offline")
        code, card = api.lookup("risk", self.query, include_inputs=True)
        self.assertEqual(code, 200, card)
        self.assertEqual(card["weather_mode"], "unavailable")
        self.assertIsNone(card["input_times"]["weather"])
        self.assertEqual(set(card["inputs"]), {"water"})
        self.assertEqual(card["input_times"]["water"], card["inputs"]["water"]["available_at"])

    def test_english_notes_from_legacy_sources_and_cache(self):
        old = "Получено 23 из 24 часов прогноза. Отсутствуют значения (2); пропуски оставлены null."
        self.override["weather"] = {"limitation": old}
        self.override["water"] = {"limitation": self.data["water"]["limitation"]}
        for _ in range(2):
            _, forecast = api.lookup("weather", self.query)
            self.assertIn("23 of 24", forecast["limitation"])
            self.assertIn("values · 2", forecast["limitation"])
            _, sample = api.lookup("water", self.query)
            self.assertIn("100 × 100 m", sample["limitation"])
            self.assertNotRegex(forecast["limitation"] + sample["limitation"], "[А-Яа-яЁё]")
            self.assertEqual(forecast["available_at"], STAMP)
            api.CACHE.clear()
        self.forecast.assert_called_once()
        self.search.assert_called_once()

    def test_legacy_read_failure_survives_translation(self):
        self.override["water"] = dict(observations=[], empty_reason="filtered_out",
            limitation="За 45 дней не найден пригодный участок воды в доступных снимках. "
                       "Не удалось прочитать часть данных (2, OSError).")
        code, result = api.lookup("water", self.query)
        self.assertEqual(code, 502)
        self.assertTrue(result["source_unavailable"])
        self.assertIn("45 days", result["limitation"])
        self.assertIn("2 (OSError)", result["limitation"])
        self.assertNotRegex(result["limitation"], "[А-Яа-яЁё]")

    def test_unknown_recheck_is_separate_from_expiry(self):
        self.search.return_value = []
        code, card = api.lookup("risk", self.query)
        self.assertEqual(code, 200, card)
        self.assertEqual(card["status"], "unknown")
        self.assertEqual(card["as_of"], STAMP)
        self.assertEqual(card["valid_until"], card["as_of"])
        self.assertEqual(api.utc(card["recheck_at"]), NOW + timedelta(seconds=api.TTL["weather"]))

    def test_weather_cache_does_not_restart_the_freshness_clock(self):
        receipt = (NOW - timedelta(seconds=870)).isoformat().replace("+00:00", "Z")
        self.override["weather"] = {"available_at": receipt}
        code, block = api.lookup("weather", self.query)
        self.assertEqual(code, 200, block)
        with api.STORE.connection() as db:
            expiry = db.execute("SELECT expires FROM cache WHERE kind='weather'").fetchone()[0]
        self.assertEqual(expiry, NOW.timestamp() + 30)

    def test_source_error_does_not_become_unknown(self):
        # Providers predating source_status can still report a failure.
        before = api.invoke
        def legacy(kind, request):
            if kind == "water":
                return dict(error="search_failed", observations=[], source="Earth Search",
                            mode="live", available_at=STAMP, limitation="Search failed")
            return before(kind, request)

        self.enterContext(patch.object(api, "invoke", legacy))
        code, result = api.lookup("risk", self.query)
        self.assertEqual(code, 502)
        self.assertNotIn("status", result)

    def test_search_failure_without_legacy_error_recovers(self):
        self.override["water"] = dict(observations=[], source_status="unavailable",
                                      errors=[dict(stage="search", code="ConnectionError")])
        code, result = api.lookup("risk", self.query)
        self.assertEqual((code, result["source_status"]), (502, "unavailable"))
        self.assertNotIn("status", result)
        with api.STORE.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM cache WHERE kind='water'").fetchone()[0], 0)
        self.override.clear()
        api.CACHE.clear()
        self.assertEqual(api.lookup("risk", self.query)[1]["status"], "routine")

    def test_empty_reasons_are_distinct_and_invalid_combinations_fail(self):
        for state, reason, stage, status in [
            ("available", "no_scenes", None, 200),
            ("available", "filtered_out", None, 200),
            ("degraded", "read_errors", "scene", 502),
            ("unavailable", "no_scenes", "search", 502),
            ("available", "read_errors", None, 502),
        ]:
            with self.subTest(state=state, reason=reason):
                self.override["water"] = dict(observations=[], source_status=state, empty_reason=reason,
                                              errors=[dict(stage=stage, code="OSError")] if stage else [])
                code, result = api.fetch("water", self.data["request"])
                self.assertEqual(code, status)
                if state == "degraded" or code == 200:
                    self.assertEqual(result["empty_reason"], reason)
                else:
                    self.assertNotIn("source_status", result)

    def test_archive_fallback_is_display_only(self):
        JsonWeatherStorage().save(self.data)
        self.forecast.side_effect = WeatherProviderError("Offline")
        code, card = api.lookup("risk", self.query)
        self.assertEqual(code, 200, card)
        self.assertEqual(card["weather_mode"], "archive")
        self.assertEqual(card["input_times"]["weather"], self.data["weather"]["available_at"])
        self.assertEqual((card["mode"], card["status"]), ("live", "routine"))
        self.assertEqual(card["data_quality"]["weather_coverage"], 0)
        self.assertNotRegex(json.dumps(card, ensure_ascii=False), "[А-Яа-яЁё]")
        _, forecast = api.lookup("weather", self.query)
        self.assertIn("unavailable", forecast["limitation"])
        self.assertNotRegex(forecast["limitation"], "[А-Яа-яЁё]")

    def test_reject_expired_assessment_and_wrong_location(self):
        for change in ({"valid_until": self.data["request"]["as_of"]},
                       {"valid_until": STAMP}, {"lon": -75}):
            with self.subTest(change=change):
                self.override["risk"] = change
                self.assertEqual(api.lookup("risk", self.query)[0], 502)

    def test_reject_wrong_water_location(self):
        self.override["water"] = {"lat": -12}
        self.assertEqual(api.lookup("risk", self.query)[0], 502)
        self.assertFalse(api.lookup("history", self.query)[1]["observations"])

    def test_weather_source_failure_and_timeout_keep_live_water(self):
        for error, expected in [(WeatherProviderError("Offline"), 502),
                                (subprocess.TimeoutExpired("weather", 23), 504)]:
            with self.subTest(code=expected), patch.object(api, "CACHE", OrderedDict()):
                self.forecast.side_effect = error
                self.assertEqual(api.lookup("weather", self.query)[0], expected)
                code, card = api.lookup("risk", self.query)
                self.assertEqual(code, 200, card)
                self.assertEqual((card["status"], card["mode"]), ("routine", "live"))
                self.assertEqual(card["weather_mode"], "unavailable")
                self.assertIsNone(card["input_times"]["weather"])
                self.assertEqual(card["data_quality"]["weather_coverage"], 0)
                self.assertEqual(card["input_times"]["water"], STAMP)

    def test_invalid_weather_is_not_a_source_outage(self):
        for invalid in ({"lat": -12}, {"forecast": "broken"},
                        {"available_at": "2030-01-01T00:00:00Z"}):
            with self.subTest(invalid=invalid), patch.object(api, "CACHE", OrderedDict()):
                self.override["weather"] = invalid
                self.assertEqual(api.lookup("risk", self.query)[0], 502)

    def test_concurrent_cold_lookups_share_one_assessment(self):
        # Hold the water request until the other risk callers join its assessment.
        ready, release = Event(), Event()
        joined = Barrier(4, timeout=4)

        def wait(timeout):
            joined.wait()
            return wait_for_result(timeout=timeout)

        def delayed_search(request):
            ready.set()
            self.assertTrue(release.wait(5))
            return self.search.return_value

        self.search.side_effect = delayed_search
        invoke = Mock(wraps=api.invoke)
        with patch.object(api, "invoke", invoke), ThreadPoolExecutor(max_workers=6) as pool:
            jobs = [pool.submit(api.lookup, "risk", self.query)]
            try:
                self.assertTrue(ready.wait(4))
                with api.LOCK:
                    future = next(v for k, v in api.PENDING.items() if k[0] == "risk")
                wait_for_result = future.result
                with patch.object(future, "result", wait):
                    jobs.extend(pool.submit(api.lookup, kind, self.query)
                                for kind in ("risk", "risk", "risk", "weather", "water"))
                    joined.wait()
                    # Neither compute slot should be occupied during satellite I/O.
                    self.assertTrue(api.ASSESSMENTS.acquire(blocking=False))
                    try:
                        self.assertTrue(api.ASSESSMENTS.acquire(blocking=False))
                        api.ASSESSMENTS.release()
                    finally:
                        api.ASSESSMENTS.release()
            finally:
                release.set()
            self.assertEqual([job.result()[0] for job in jobs], [200] * len(jobs))
        self.assertCountEqual([call.args[0] for call in invoke.call_args_list],
                              ["risk", "water", "weather"])
        self.assertFalse(api.PENDING)

    def test_same_reservoir_different_coordinates(self):
        other = urlencode(dict(reservoir_id=self.data["request"]["reservoir_id"], lat=32.83, lon=35.60))
        self.search.side_effect = lambda req: [] if req["lat"] == 32.83 else self.search.return_value
        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = list(pool.map(lambda query: api.lookup("risk", query), [self.query, other]))
        self.assertEqual((a[0], b[0]), (200, 200))
        self.assertEqual((a[1]["status"], b[1]["status"]), ("routine", "unknown"))
        self.assertEqual((b[1]["lat"], b[1]["lon"]), (32.83, 35.60))
        self.assertFalse(api.lookup("history", other)[1]["observations"])
        self.assertEqual(len(api.lookup("history", self.query)[1]["observations"]), 2)
        self.assertEqual(api.lookup("risk", self.query)[1]["status"], "routine")
        self.assertEqual(self.search.call_count, 2)

    def test_provider_timeouts_release_workers(self):
        invoke = api.invoke
        for failed in ("risk", "weather", "water"):
            def timeout(kind, payload):
                if kind == failed:
                    raise subprocess.TimeoutExpired(kind, api.TIMEOUT[kind])
                return invoke(kind, payload)

            with self.subTest(kind=failed), patch.object(api, "invoke", timeout):
                query_kind = "weather" if failed == "weather" else "risk"
                with patch.multiple(api, STORE=None, CACHE=OrderedDict()):
                    self.assertEqual(api.lookup(query_kind, self.query)[0], 504)
                    self.assertFalse(api.PENDING)
        self.assertEqual(api.lookup("risk", self.query)[0], 200)
