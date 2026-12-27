"""Open-Meteo forecast provider. Uses only the Python standard library."""
from __future__ import annotations
import json
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from typing import Any, Callable
from ..models import WeatherProviderError, isoformat_z

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"

class OpenMeteoProvider:
    def __init__(self, timeout: float = 15.0, opener: Callable[..., Any] | None = None):
        self.timeout = timeout
        self.opener = opener or urlopen

    def get_forecast(self, lat: float, lon: float, as_of: datetime, horizon_hours: int) -> dict[str, Any]:
        end = as_of + timedelta(hours=horizon_hours)
        forecast_days = min(16, max(1, (end.date() - as_of.date()).days + 1))
        params = urlencode({"latitude": lat, "longitude": lon,
            "hourly": "temperature_2m,wind_speed_10m", "temperature_unit": "celsius",
            "wind_speed_unit": "ms", "timezone": "UTC", "forecast_days": forecast_days})
        req = Request(f"{OPEN_METEO_URL}?{params}", headers={"User-Agent": "FreshwaterEarlyWarning/1.0"})
        try:
            with self.opener(req, timeout=self.timeout) as response:
                raw = response.read()
            payload = json.loads(raw.decode("utf-8"))
        except HTTPError as exc:
            raise WeatherProviderError(f"Open-Meteo returned HTTP {exc.code}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise WeatherProviderError(f"Could not reach Open-Meteo: {exc}") from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise WeatherProviderError("Open-Meteo returned an unreadable response") from exc
        if not isinstance(payload, dict) or "hourly" not in payload:
            reason = payload.get("reason", "missing hourly data") if isinstance(payload, dict) else "invalid response"
            raise WeatherProviderError(f"Open-Meteo response error: {reason}")
        hourly = payload.get("hourly") or {}
        if not isinstance(hourly, dict) or not isinstance(hourly.get("time"), list):
            raise WeatherProviderError("Open-Meteo response is missing hourly.time")
        times = hourly["time"]
        temperatures, winds = hourly.get("temperature_2m") or [], hourly.get("wind_speed_10m") or []
        if not isinstance(temperatures, list) or not isinstance(winds, list):
            raise WeatherProviderError("Open-Meteo returned invalid hourly value arrays")
        forecast = []
        for index, time_value in enumerate(times):
            try:
                forecast_time = datetime.fromisoformat(time_value.replace("Z", "+00:00"))
                if forecast_time.tzinfo is None:
                    forecast_time = forecast_time.replace(tzinfo=timezone.utc)
                forecast_time = forecast_time.astimezone(timezone.utc)
            except (AttributeError, ValueError, TypeError):
                continue
            if not (as_of <= forecast_time <= end):
                continue
            temp = temperatures[index] if index < len(temperatures) else None
            wind = winds[index] if index < len(winds) else None
            forecast.append({"for_time": isoformat_z(forecast_time), "air_temp_c": temp,
                "wind_m_s": wind, "missing_fields": [name for name, value in
                (("air_temp_c", temp), ("wind_m_s", wind)) if value is None]})
        return {"forecast": forecast, "provider_timezone": payload.get("timezone", "UTC"),
            "units": {"air_temp_c": (hourly.get("temperature_2m") is not None and
                (payload.get("hourly_units") or {}).get("temperature_2m")) or "°C",
                "wind_m_s": (hourly.get("wind_speed_10m") is not None and
                (payload.get("hourly_units") or {}).get("wind_speed_10m")) or "m/s"}}
