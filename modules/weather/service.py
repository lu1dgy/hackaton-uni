"""Public service API used by the application backend."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any
from .models import validate_request, isoformat_z
from .providers.open_meteo import OpenMeteoProvider
from .storage import JsonWeatherStorage

class WeatherService:
    def __init__(self, provider: Any | None = None, storage: JsonWeatherStorage | None = None):
        self.provider = provider or OpenMeteoProvider()
        self.storage = storage or JsonWeatherStorage()

    def fetch(self, request: dict[str, Any], save: bool = True) -> dict[str, Any]:
        validated = validate_request(request)
        data = self.provider.get_forecast(validated["lat"], validated["lon"],
            validated["as_of"], validated["horizon_hours"])
        limitation = "Forecast only; no station observations or water-quality/toxin measurements are included."
        if not data["forecast"]:
            limitation += " No hourly forecast points were available in the requested time interval."
        weather = {"mode": "live", "source": "open-meteo",
            "available_at": isoformat_z(datetime.now(timezone.utc)),
            "issued_at": None, "forecast": data["forecast"], "observations": [],
            "units": data["units"], "provider_timezone": data["provider_timezone"],
            "limitation": limitation}
        if save:
            self.storage.save({"request": request, "weather": weather})
        return weather

    def fetch_result(self, request: dict[str, Any], save: bool = True) -> dict[str, Any]:
        weather = self.fetch(request, save=False)
        result = {"request": request, "weather": weather}
        if save:
            self.storage.save(result)
        return result

    def load_saved(self, reservoir_id: str) -> dict[str, Any]:
        return self.storage.load(reservoir_id)
