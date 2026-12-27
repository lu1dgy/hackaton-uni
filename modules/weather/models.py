"""Input validation and response helpers for the weather module."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any

class WeatherError(Exception):
    """Base class for expected weather-module errors."""

class RequestValidationError(WeatherError):
    pass

class WeatherProviderError(WeatherError):
    pass

def utc_now() -> datetime:
    return datetime.now(timezone.utc)

def parse_datetime(value: str, field_name: str = "datetime") -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise RequestValidationError(f"'{field_name}' must be a non-empty ISO-8601 string")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise RequestValidationError(f"'{field_name}' is not a valid ISO-8601 datetime") from exc
    if parsed.tzinfo is None:
        raise RequestValidationError(f"'{field_name}' must include a timezone (preferably Z/UTC)")
    return parsed.astimezone(timezone.utc)

def validate_request(request: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(request, dict):
        raise RequestValidationError("request must be a JSON object")
    reservoir_id = request.get("reservoir_id")
    if not isinstance(reservoir_id, str) or not reservoir_id.strip():
        raise RequestValidationError("'reservoir_id' must be a non-empty string")
    try:
        if isinstance(request["lat"], bool) or isinstance(request["lon"], bool):
            raise ValueError("boolean coordinates are not valid")
        lat, lon = float(request["lat"]), float(request["lon"])
    except (KeyError, TypeError, ValueError) as exc:
        raise RequestValidationError("'lat' and 'lon' must be numeric") from exc
    if not -90 <= lat <= 90:
        raise RequestValidationError("'lat' must be between -90 and 90")
    if not -180 <= lon <= 180:
        raise RequestValidationError("'lon' must be between -180 and 180")
    as_of = parse_datetime(request.get("as_of"), "as_of")
    raw_horizon = request.get("horizon_hours")
    if isinstance(raw_horizon, bool):
        raise RequestValidationError("'horizon_hours' must be an integer")
    try:
        horizon = int(raw_horizon)
        if float(raw_horizon) != horizon:
            raise ValueError("fractional horizon")
    except (TypeError, ValueError) as exc:
        raise RequestValidationError("'horizon_hours' must be an integer") from exc
    if horizon < 1 or horizon > 24 * 16:
        raise RequestValidationError("'horizon_hours' must be between 1 and 384 (16 days)")
    return {"reservoir_id": reservoir_id.strip(), "lat": lat, "lon": lon,
            "as_of": as_of, "horizon_hours": horizon}

def isoformat_z(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
