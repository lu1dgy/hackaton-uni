"""Open-Meteo hourly forecast adapter; standard library, no API key."""
from __future__ import annotations

import json
import ssl
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from ..models import (FIELDS, WeatherProviderError, isoformat_z, select_forecast,
                      utc_now, finite_number)

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
WIND_DIRECTION = "wind_direction_10m"


def _open_https(request, *, timeout):
    # Add the Mozilla roots for Python installs without a populated CA store.
    context = ssl.create_default_context()
    try:
        import certifi
    except ImportError:
        pass
    else:
        context.load_verify_locations(cafile=certifi.where())
    return urlopen(request, timeout=timeout, context=context)


class OpenMeteoProvider:
    def __init__(self, timeout=15.0, opener=None, clock=utc_now):
        self.timeout = timeout
        self.opener = opener or _open_https
        self.clock = clock

    def get_forecast(self, lat, lon, as_of, horizon_hours):
        # Allow for the current partial hour and an hour rollover during the request.
        params = urlencode({"latitude": lat, "longitude": lon,
                            "hourly": ",".join((*FIELDS, WIND_DIRECTION)),
                            "forecast_hours": min(384, horizon_hours + 2),
                            "temperature_unit": "celsius", "wind_speed_unit": "ms",
                            "precipitation_unit": "mm", "timezone": "GMT",
                            "cell_selection": "nearest"})
        req = Request(f"{OPEN_METEO_URL}?{params}",
                      headers={"User-Agent": "AlgaDoc/2.0", "Cache-Control": "no-cache"})
        try:
            with self.opener(req, timeout=self.timeout) as response:
                raw = response.read(2_000_001)
            received = self.clock()
            if len(raw) > 2_000_000:
                raise WeatherProviderError("Open-Meteo response is too large")
            payload = json.loads(raw.decode("utf-8"))
        except HTTPError as exc:
            raise WeatherProviderError(f"Open-Meteo HTTP {exc.code}") from exc
        except (URLError, TimeoutError, OSError, HTTPException) as exc:
            raise WeatherProviderError(f"Open-Meteo connection failed: {type(exc).__name__}") from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise WeatherProviderError("Open-Meteo response is not valid JSON") from exc
        if not isinstance(payload, dict) or payload.get("error"):
            raise WeatherProviderError("Open-Meteo returned an error")
        if type(payload.get("utc_offset_seconds")) is not int or payload["utc_offset_seconds"] != 0:
            raise WeatherProviderError("Open-Meteo response is not UTC")
        hourly = payload.get("hourly")
        if not isinstance(hourly, dict) or not isinstance(hourly.get("time"), list):
            raise WeatherProviderError("Open-Meteo hourly.time is missing")
        expected_units = {"temperature_2m": "°C", "wind_speed_10m": "m/s",
                          "precipitation": "mm", "shortwave_radiation": "W/m²"}
        units = payload.get("hourly_units")
        if not isinstance(units, dict) or any(
            units.get(k) != u for k, u in expected_units.items() if k in hourly
        ):
            raise WeatherProviderError("Open-Meteo returned unexpected hourly units")
        series = {}
        for field in FIELDS:
            value = hourly.get(field)
            if value is not None and not isinstance(value, list):
                raise WeatherProviderError(f"Invalid hourly array: {field}")
            series[field] = value or []
        # Direction is optional and independent of the four required weather fields.
        directions = hourly.get(WIND_DIRECTION)
        has_directions = units.get(WIND_DIRECTION) == "°" and isinstance(directions, list)
        rows = []
        for i, stamp in enumerate(hourly["time"]):
            if not isinstance(stamp, str):
                continue
            # Open-Meteo GMT timestamps normally omit their UTC suffix.
            stamp = stamp + "Z" if len(stamp) == 16 else stamp
            row = {"for_time": stamp, **{
                key: finite_number(series[field][i]) if i < len(series[field]) else None
                for field, key in FIELDS.items()}}
            if has_directions:
                row["wind_from_deg"] = directions[i] if i < len(directions) else None
            rows.append(row)
        # Timestamp is first receipt, not forecast issue time.
        return {"forecast": select_forecast(rows, received, horizon_hours),
                "available_at": isoformat_z(received), "issued_at": None}
