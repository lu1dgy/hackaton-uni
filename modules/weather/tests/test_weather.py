"""Contract regression and acceptance tests: no network required."""
import copy
import json
import os
import ssl
import tempfile
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError
from urllib.parse import urlsplit, parse_qs

from modules.weather import WeatherService, RequestValidationError, WeatherProviderError
from modules.weather.models import FIELDS, UNITS, isoformat_z, forecast_slots
from modules.weather.provider import weather
from modules.weather.providers.open_meteo import OpenMeteoProvider
from modules.weather.storage import JsonWeatherStorage, WeatherStorageError

NOW = datetime(2026, 12, 27, 16, 18, tzinfo=timezone.utc)
BASE = {"reservoir_id": "kinneret", "lat": 32.82, "lon": 35.59,
        "as_of": isoformat_z(NOW), "horizon_hours": 24}
FIXTURES = Path(__file__).resolve().parents[1] / "examples"


class Clock:
    def __init__(self, now=NOW): self.now = now
    def __call__(self): return self.now
    def advance(self, seconds): self.now += timedelta(seconds=seconds)


class Response:
    def __init__(self, payload): self.payload = payload
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self, *args): return json.dumps(self.payload).encode()


class FakeHttp:
    def __init__(self, clock):
        self.clock, self.calls = clock, []
        self.fail = False
        self.modify = lambda p: None
        self.advance = 0

    def __call__(self, req, **kwargs):
        params = {k: v[0] for k, v in parse_qs(urlsplit(req.full_url).query).items()}
        self.calls.append(params)
        if self.fail: raise URLError("fixture failure")
        self.clock.advance(self.advance)
        base = self.clock().replace(minute=0, second=0, microsecond=0)
        count = int(params["forecast_hours"])
        payload = {"utc_offset_seconds": 0, "timezone": "GMT",
                   "hourly_units": dict(zip(FIELDS, UNITS.values())),
                   "hourly": {"time": [(base + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M")
                                       for i in range(count)]}}
        # Location-dependent data make accidental cache mixing detectable.
        for key in FIELDS:
            payload["hourly"][key] = [float(params["latitude"]) + i for i in range(count)]
        self.modify(payload)
        return Response(payload)


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.clock = Clock()
        self.http = FakeHttp(self.clock)
        self.storage = JsonWeatherStorage(self.temp.name)
        self.service = WeatherService(OpenMeteoProvider(opener=self.http, clock=self.clock),
                                      self.storage, clock=self.clock)
    def q(self, **kwargs):
        return {**BASE, "as_of": isoformat_z(self.clock()), **kwargs}
    def get(self, **kwargs):
        return self.service.fetch_result(self.q(**kwargs), mode="live")

    def assert_contract(self, result, count):
        q, w = result["request"], result["weather"]
        self.assertEqual(set(w), {"mode","source","available_at","issued_at","forecast","observations","limitation"})
        self.assertEqual(len(w["forecast"]), count)
        self.assertEqual(w["observations"], [])
        self.assertIsNone(w["issued_at"])
        if w["available_at"]:
            self.assertLessEqual(datetime.fromisoformat(w["available_at"]),
                                 datetime.fromisoformat(q["as_of"]))
        for row in w["forecast"]:
            self.assertEqual(set(row) - {"wind_from_deg"}, {"for_time", *UNITS})
        self.assertEqual([x["for_time"] for x in w["forecast"]],
                         forecast_slots(datetime.fromisoformat(q["as_of"].replace("Z","+00:00")), q["horizon_hours"])[:count])

    def test_eight_lakes_and_additional_points(self):
        points = json.loads((FIXTURES/"weather_acceptance_requests.json").read_text())
        self.assertEqual(len(points), 11)
        for q in points:
            with self.subTest(id=q["reservoir_id"]):
                request = {**q, "as_of": isoformat_z(self.clock())}
                result = self.service.fetch_result(request, mode="live")
                self.assert_contract(result, q["horizon_hours"])
                self.assertEqual(result["request"], request)
                self.assertEqual(self.http.calls[-1]["latitude"], str(float(q["lat"])))
                self.assertEqual(self.http.calls[-1]["longitude"], str(float(q["lon"])))
        self.assertEqual(len(self.http.calls), 11)

    def test_provider_parameters(self):
        self.get()
        p = self.http.calls[0]
        self.assertEqual(p["hourly"], ",".join((*FIELDS, "wind_direction_10m")))
        self.assertEqual((p["timezone"],p["wind_speed_unit"],p["temperature_unit"],
                          p["precipitation_unit"],p["cell_selection"]),("GMT","ms","celsius","mm","nearest"))

    def test_wind_direction_survives_cache_without_changing_coverage(self):
        def add_direction(p):
            p["hourly_units"]["wind_direction_10m"] = "°"
            p["hourly"]["wind_direction_10m"] = [23, 270, 360, 0, 12.5, None, -1, 361, True, "35"]
        self.http.modify = add_direction
        result = self.get(horizon_hours=10)
        self.assert_contract(result, 10)
        forecast = result["weather"]["forecast"]
        self.assertEqual([r["wind_from_deg"] for r in forecast],
                         [270, 360, 0, 12.5, None, None, None, None, None, None])
        self.assertNotIn("null", result["weather"]["limitation"])
        self.assertEqual(self.get(horizon_hours=10)["weather"]["forecast"], forecast)
        self.assertEqual(self.service.fetch(result["request"], mode="archive")["forecast"], forecast)
        self.assertEqual(len(self.http.calls), 1)

    def test_optional_direction_with_bad_units_or_shape_is_ignored(self):
        for i, (unit, values) in enumerate([("rad", [1, 2]), ("°", "270")]):
            with self.subTest(unit=unit):
                def add_direction(p):
                    p["hourly_units"]["wind_direction_10m"] = unit
                    p["hourly"]["wind_direction_10m"] = values
                self.http.modify = add_direction
                result = self.get(horizon_hours=i+1)
                self.assert_contract(result, i+1)
                self.assertNotIn("wind_from_deg", result["weather"]["forecast"][0])
                self.assertNotIn("null", result["weather"]["limitation"])

    def test_exact_hours_at_boundary(self):
        self.clock.now = NOW.replace(minute=0)
        self.assert_contract(self.get(horizon_hours=6), 6)
        self.assert_contract(self.get(horizon_hours=24), 24)

    def test_hour_rollover_during_provider_request(self):
        self.clock.now = NOW.replace(minute=59, second=59)
        self.http.advance = 2
        result = self.get(horizon_hours=6)
        self.assert_contract(result, 6)
        self.assertEqual(result["weather"]["forecast"][0]["for_time"], "2026-12-27T18:00:00Z")

    def test_negative_coordinates(self):
        result = self.get(lat=-16.0, lon=-69.0)
        self.assert_contract(result, 24)
        self.assertEqual(result["weather"]["forecast"][0]["air_temp_c"],-15.0)

    def test_missing_value_is_null_not_zero(self):
        self.http.modify = lambda p: p["hourly"]["precipitation"].__setitem__(1,None)
        w = self.get()["weather"]
        self.assertIsNone(w["forecast"][0]["precip_mm"])
        self.assertIn("null",w["limitation"])

    def test_missing_array_preserves_other_values(self):
        self.http.modify = lambda p: p["hourly"].pop("shortwave_radiation")
        w = self.get()["weather"]
        self.assertTrue(all(x["shortwave_w_m2"] is None for x in w["forecast"]))
        self.assertIsNotNone(w["forecast"][0]["air_temp_c"])

    def test_partial_hours_not_invented(self):
        self.http.modify = lambda p: p["hourly"]["time"].__delitem__(slice(4,None))
        w = self.get(horizon_hours=6)["weather"]
        self.assertEqual(len(w["forecast"]),3)
        self.assertIn("3 из 6",w["limitation"])

    def test_fresh_cache_reuse_and_expiry(self):
        a=self.get()
        self.clock.advance(60)
        b=self.get()
        self.assertEqual(len(self.http.calls),1)
        self.assertEqual(a["weather"]["available_at"],b["weather"]["available_at"])
        self.assertIn("возраст 60",b["weather"]["limitation"])
        self.clock.advance(901)
        self.get()
        self.assertEqual(len(self.http.calls),2)

    def test_new_hour_refreshes_even_with_fresh_cache(self):
        self.clock.now = NOW.replace(minute=59,second=59)
        self.get()
        self.clock.advance(2)
        self.assert_contract(self.get(),24)
        self.assertEqual(len(self.http.calls),2)

    def test_a_b_a_isolation_and_coordinates_change(self):
        a=self.get(reservoir_id="site/A",lat=1)
        b=self.get(reservoir_id="site A",lat=-1)
        self.assertNotEqual(a["weather"]["forecast"],b["weather"]["forecast"])
        self.assertEqual(self.get(reservoir_id="site/A",lat=1)["weather"]["forecast"],a["weather"]["forecast"])
        self.assertEqual(len(self.http.calls),2)
        self.get(reservoir_id="site/A",lat=2)
        self.get(reservoir_id="site/A",lat=2,horizon_hours=6)
        self.assertEqual(len(self.http.calls),4)
        with self.assertRaises(WeatherStorageError): self.service.load_saved("site/A")

    def test_api_failure_empty(self):
        self.http.fail=True
        w=self.get()["weather"]
        self.assertEqual(w["forecast"],[])
        self.assertIn("недоступен",w["limitation"])
        self.assertEqual(w["mode"],"live")

    def test_api_failure_fallback_age_and_preserve(self):
        a=self.get()
        self.clock.advance(901)
        self.http.fail=True
        b=self.get()
        self.assertEqual(b["weather"]["mode"],"archive")
        self.assertEqual(b["weather"]["available_at"],a["weather"]["available_at"])
        self.assertIn("901",b["weather"]["limitation"])
        old=self.storage.latest(self.q(),self.clock())
        self.assertEqual(old["weather"],a["weather"])

    def test_fallback_limit(self):
        self.get()
        self.clock.advance(21601)
        self.http.fail=True
        self.assertEqual(self.get()["weather"]["forecast"],[])

    def test_historical_snapshot_cutoff(self):
        first=self.get()
        self.clock.advance(901)
        self.get()
        before=self.service.fetch_result(self.q(as_of=isoformat_z(NOW-timedelta(seconds=1))),mode="archive")
        self.assertFalse(before["weather"]["forecast"])
        at=self.service.fetch_result(self.q(as_of=isoformat_z(NOW)),mode="archive")
        self.assertEqual(at["weather"]["mode"],"archive")
        self.assertEqual(at["weather"]["available_at"],first["weather"]["available_at"])
        self.assertEqual(len(self.http.calls),2)

    def test_old_auto_uses_archive_without_network(self):
        self.clock.advance(3600)
        r=self.service.fetch_result(BASE)
        self.assertEqual(r["weather"]["mode"],"archive")
        self.assertFalse(self.http.calls)
        with self.assertRaises(RequestValidationError): self.service.fetch(BASE,mode="live")

    def test_simulation_isolated(self):
        q=self.q(reservoir_id="demo-01",horizon_hours=6)
        fixture={"request":q,"weather":{"mode":"simulation","source":"fixture",
                   "available_at":q["as_of"],"issued_at":None,"forecast":[
                       {"for_time":forecast_slots(self.clock(),6)[0],"air_temp_c":20,"wind_m_s":2}],
                   "observations":[],"limitation":""}}
        r=self.service.fetch_result(q,mode="simulation",snapshot=fixture)
        self.assertEqual(r["weather"]["mode"],"simulation")
        self.assertIsNone(r["weather"]["forecast"][0]["precip_mm"])
        self.assertFalse(self.http.calls)
        self.assertFalse(list(Path(self.temp.name).rglob("*.json")))
        with self.assertRaises(RequestValidationError): self.service.fetch(q,mode="archive",snapshot=fixture)
        with self.assertRaises(RequestValidationError): self.service.fetch(q,mode="live")

    def test_archive_identity_mismatch(self):
        snap=self.get()
        with self.assertRaises(RequestValidationError):
            self.service.fetch(self.q(lon=-10),mode="archive",snapshot=snap)

    def test_archive_future_snapshot_rejected(self):
        snap=self.get()
        with self.assertRaises(RequestValidationError):
            self.service.fetch(self.q(as_of=isoformat_z(NOW-timedelta(seconds=1))),mode="archive",snapshot=snap)

    def test_offline_unique_snapshot(self):
        a=self.get()
        # Legacy load uses system UTC; the test uses a fixed future clock,
        # so use explicit archive lookup with injected clock instead.
        b=self.service.fetch_result(self.q(),mode="archive")
        self.assertEqual(b["weather"]["forecast"],a["weather"]["forecast"])
        self.assertEqual(b["weather"]["mode"],"archive")

    def test_invalid_requests(self):
        for patch in ({"lat":120},{"lon":-181},{"lat":True},{"lat":float("nan")},
                      {"horizon_hours":2.5},{"horizon_hours":0},{"horizon_hours":True},
                      {"as_of":"2026-12-27T08:00:00"},{"reservoir_id":" "},
                      {"as_of":"2026-12-28T00:00:00Z"}):
            with self.subTest(patch=patch):
                with self.assertRaises(RequestValidationError): self.service.fetch(self.q(**patch),mode="live")

    def test_non_utc_response_rejected(self):
        self.http.modify=lambda p:p.update(utc_offset_seconds=3600)
        self.assertFalse(self.get()["weather"]["forecast"])

    def test_wrong_units_rejected(self):
        self.http.modify=lambda p:p["hourly_units"].update(wind_speed_10m="km/h")
        self.assertFalse(self.get()["weather"]["forecast"])

    def test_malformed_payload_rejected(self):
        self.http.modify=lambda p:p.pop("hourly")
        self.assertFalse(self.get()["weather"]["forecast"])

    def test_reopen_storage(self):
        a=self.get()
        second=WeatherService(storage=JsonWeatherStorage(self.temp.name),clock=self.clock)
        self.assertEqual(second.fetch(self.q(),mode="archive")["forecast"],a["weather"]["forecast"])

    def test_team_archive_example(self):
        record = json.loads((FIXTURES/"weather_archive_response.json").read_text())
        self.clock.now = datetime.fromisoformat(record["request"]["as_of"].replace("Z","+00:00"))
        r = self.service.fetch_result(record["request"], mode="archive", snapshot=record)
        self.assertEqual(r["weather"]["forecast"],record["weather"]["forecast"])
        self.assertEqual(r["weather"]["available_at"],record["weather"]["available_at"])
        self.assert_contract(r,6)
        self.assertFalse(self.http.calls)

    def test_cli_archive_success(self):
        example=FIXTURES/"weather_archive_response.json"
        cmd=[sys.executable,"-m","modules.weather.cli","--request",str(example),
             "--mode","archive","--snapshot",str(example),"--storage",self.temp.name]
        run=subprocess.run(cmd,capture_output=True,text=True,check=True)
        r=json.loads(run.stdout)
        self.assertEqual(r["weather"]["mode"],"archive")
        self.assert_contract(r,6)

    def test_cli_invalid_request(self):
        path=Path(self.temp.name)/"bad.json"
        path.write_text(json.dumps(self.q(lat=91)))
        run=subprocess.run([sys.executable,"-m","modules.weather.cli","--request",str(path)],
                           capture_output=True,text=True)
        self.assertEqual(run.returncode,1)
        self.assertIn("error",json.loads(run.stderr))

    def test_precise_historical_cutoff_and_receipt(self):
        current=NOW.replace(microsecond=500000)
        self.clock.now=current
        r=self.get()
        self.assertEqual(r["weather"]["available_at"],isoformat_z(current))
        earlier=self.q(as_of=isoformat_z(current-timedelta(microseconds=1)))
        self.assertFalse(self.service.fetch(earlier,mode="archive")["forecast"])

    def test_no_mutation_of_request(self):
        q=self.q()
        before=copy.deepcopy(q)
        self.service.fetch(q)
        self.assertEqual(q,before)


class ServerProviderTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cache = Path(directory.name) / "weather"
        self.enterContext(patch.dict(os.environ, ALGADOC_CACHE_DIR=directory.name))
        clock = self.clock = Clock(NOW.replace(microsecond=123456))

        class FixedTime(datetime):
            @classmethod
            def now(cls, tz):
                return clock().astimezone(tz)

        self.enterContext(patch("modules.weather.models.datetime", FixedTime))
        self.http = FakeHttp(clock)
        self.open = self.enterContext(patch(
            "modules.weather.providers.open_meteo.urlopen", side_effect=self.http))

    def request(self):
        return {**BASE, "as_of": isoformat_z(self.clock()), "horizon_hours": 6}

    def test_server_uses_verified_https_and_private_cache(self):
        request = self.request()
        first = weather(request)
        self.assertEqual(first["mode"], "live")
        self.assertEqual(first["available_at"], request["as_of"])
        self.assertEqual(len(first["forecast"]), 6)
        self.assertEqual(len(list(self.cache.glob("*/*.json"))), 1)
        self.assertEqual(weather(request)["forecast"], first["forecast"])
        self.open.assert_called_once()
        context = self.open.call_args.kwargs["context"]
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)

    def test_verified_https_without_certifi(self):
        with patch.dict(sys.modules, {"certifi": None}):
            self.assertEqual(len(weather(self.request())["forecast"]), 6)
        context = self.open.call_args.kwargs["context"]
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)

    def test_truncated_http_response_has_a_reason_and_no_snapshot(self):
        self.open.side_effect = IncompleteRead(b"{")
        result = weather(self.request())
        self.assertEqual(result["forecast"], [])
        self.assertIn("IncompleteRead", result["limitation"])
        self.assertFalse(self.cache.exists())

    def test_server_preserves_archive_and_rejects_old_live_requests(self):
        request = self.request()
        first = weather(request)
        self.clock.advance(3600)
        self.http.fail = True
        with self.assertRaises(RequestValidationError):
            weather(request)
        fallback = weather(self.request())
        self.assertEqual(fallback["mode"], "archive")
        self.assertEqual(fallback["available_at"], first["available_at"])
        self.assertEqual(fallback["forecast"], first["forecast"][1:])
        self.assertIn("3600", fallback["limitation"])
        self.assertEqual(len(list(self.cache.glob("*/*.json"))), 1)

    def test_default_cache_location(self):
        with patch.dict(os.environ, ALGADOC_CACHE_DIR=""):
            self.assertEqual(JsonWeatherStorage().directory,
                             Path.home() / ".cache" / "algadoc" / "weather")


if __name__ == "__main__":
    unittest.main()
