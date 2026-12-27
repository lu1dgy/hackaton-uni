from __future__ import annotations
import json
import tempfile
import unittest
from datetime import datetime, timezone
from modules.weather import WeatherService, RequestValidationError
from modules.weather.models import WeatherProviderError
from modules.weather.providers.open_meteo import OpenMeteoProvider
from modules.weather.storage import JsonWeatherStorage, WeatherStorageError

REQUEST = {"reservoir_id":"demo-01","lat":32.82,"lon":35.59,
           "as_of":"2026-12-27T08:00:00Z","horizon_hours":24}

class FakeProvider:
    def get_forecast(self, lat, lon, as_of, horizon_hours):
        return {"forecast":[{"for_time":"2026-12-27T09:00:00Z","air_temp_c":21.5,
                "wind_m_s":3.2,"missing_fields":[]}],
                "provider_timezone":"UTC","units":{"air_temp_c":"°C","wind_m_s":"m/s"}}

class WeatherModuleTests(unittest.TestCase):
    def test_fetch_returns_shared_weather_contract(self):
        with tempfile.TemporaryDirectory() as temp:
            result=WeatherService(provider=FakeProvider(),storage=JsonWeatherStorage(temp)).fetch_result(REQUEST)
            self.assertEqual(result["weather"]["source"],"open-meteo")
            self.assertEqual(result["weather"]["mode"],"live")
            self.assertIsNone(result["weather"]["issued_at"])
            self.assertEqual(result["weather"]["observations"],[])
            self.assertEqual(result["weather"]["forecast"][0]["air_temp_c"],21.5)

    def test_failed_provider_does_not_overwrite_previous_snapshot(self):
        class BrokenProvider:
            def get_forecast(self,*args,**kwargs): raise WeatherProviderError("simulated network failure")
        with tempfile.TemporaryDirectory() as temp:
            storage=JsonWeatherStorage(temp)
            original=WeatherService(provider=FakeProvider(),storage=storage).fetch_result(REQUEST)
            with self.assertRaises(WeatherProviderError):
                WeatherService(provider=BrokenProvider(),storage=storage).fetch_result(REQUEST)
            self.assertEqual(storage.load("demo-01"),original)

    def test_saved_result_can_be_loaded_offline(self):
        with tempfile.TemporaryDirectory() as temp:
            storage=JsonWeatherStorage(temp)
            expected=WeatherService(provider=FakeProvider(),storage=storage).fetch_result(REQUEST)
            self.assertEqual(storage.load("demo-01"),expected)

    def test_invalid_coordinates_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(RequestValidationError):
                WeatherService(provider=FakeProvider(),storage=JsonWeatherStorage(temp)).fetch(dict(REQUEST,lat=120),save=False)

    def test_fractional_horizon_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(RequestValidationError):
                WeatherService(provider=FakeProvider(),storage=JsonWeatherStorage(temp)).fetch(dict(REQUEST,horizon_hours=2.5),save=False)

    def test_timezone_is_required(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(RequestValidationError):
                WeatherService(provider=FakeProvider(),storage=JsonWeatherStorage(temp)).fetch(dict(REQUEST,as_of="2026-12-27T08:00:00"),save=False)

    def test_missing_saved_result_has_clear_error(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(WeatherStorageError): JsonWeatherStorage(temp).load("not-here")

class FakeHttpResponse:
    def __init__(self,payload): self.payload=payload
    def __enter__(self): return self
    def __exit__(self,*args): return False
    def read(self): return json.dumps(self.payload).encode("utf-8")

class OpenMeteoProviderTests(unittest.TestCase):
    def test_provider_parses_hourly_forecast_and_units(self):
        payload={"timezone":"UTC","hourly_units":{"temperature_2m":"°C","wind_speed_10m":"m/s"},
                 "hourly":{"time":["2026-12-27T09:00","2026-12-27T10:00"],
                 "temperature_2m":[21,None],"wind_speed_10m":[3.0,3.5]}}
        provider=OpenMeteoProvider(opener=lambda *a,**k:FakeHttpResponse(payload))
        result=provider.get_forecast(32.82,35.59,datetime(2026,12,27,8,tzinfo=timezone.utc),3)
        self.assertEqual(len(result["forecast"]),2)
        self.assertEqual(result["forecast"][0]["for_time"],"2026-12-27T09:00:00Z")
        self.assertIsNone(result["forecast"][1]["air_temp_c"])
        self.assertEqual(result["forecast"][1]["missing_fields"],["air_temp_c"])
        self.assertEqual(result["units"]["wind_m_s"],"m/s")

    def test_provider_rejects_malformed_hourly_payload(self):
        provider=OpenMeteoProvider(opener=lambda *a,**k:FakeHttpResponse({"timezone":"UTC","hourly":{"temperature_2m":[20]}}))
        with self.assertRaises(WeatherProviderError):
            provider.get_forecast(32.82,35.59,datetime(2026,12,27,8,tzinfo=timezone.utc),3)

if __name__=="__main__": unittest.main()
