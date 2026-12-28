"""Shared request validation, timestamps and forecast normalization."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any


class WeatherError(Exception):
    """Base class for weather module errors."""


class RequestValidationError(WeatherError):
    pass


class WeatherProviderError(WeatherError):
    pass


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_datetime(value: str, field_name: str = "datetime") -> datetime:
    if not isinstance(value, str):
        raise RequestValidationError(f"{field_name} must be an ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("missing timezone")
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise RequestValidationError(f"{field_name} must include a valid timezone") from exc


def isoformat_z(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="auto").replace("+00:00", "Z")


def validate_request(request: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(request, dict):
        raise RequestValidationError("request must be a JSON object")
    rid = request.get("reservoir_id")
    if not isinstance(rid, str) or not rid.strip() or rid != rid.strip():
        raise RequestValidationError("reservoir_id must be a non-empty string without outer whitespace")
    try:
        lat, lon = request["lat"], request["lon"]
        if type(lat) not in (float, int) or type(lon) not in (float, int):
            raise ValueError("coordinates must be numbers")
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("coordinates outside WGS84")
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise RequestValidationError("lat/lon must be finite WGS84 decimal degrees") from exc
    horizon = request.get("horizon_hours")
    if type(horizon) is not int or not 1 <= horizon <= 384:
        raise RequestValidationError("horizon_hours must be an integer in 1..384")
    return {"reservoir_id": rid, "lat": float(lat) or 0.0, "lon": float(lon) or 0.0,
            "as_of": parse_datetime(request.get("as_of"), "as_of"), "horizon_hours": horizon}


def canonical_request(request: dict[str, Any]) -> dict[str, Any]:
    q = validate_request(request)
    q["as_of"] = isoformat_z(q["as_of"])
    return q


def identity(request: dict[str, Any]) -> tuple:
    q = validate_request(request)
    return q["reservoir_id"], q["lat"], q["lon"], q["horizon_hours"]


FIELDS = {"temperature_2m": "air_temp_c", "wind_speed_10m": "wind_m_s",
          "precipitation": "precip_mm", "shortwave_radiation": "shortwave_w_m2"}
UNITS = {"air_temp_c": "°C", "wind_m_s": "m/s", "precip_mm": "mm", "shortwave_w_m2": "W/m²"}


def finite_number(value):
    if type(value) not in (int, float):
        return None
    try:
        return value if math.isfinite(value) else None
    except OverflowError:
        return None


def forecast_slots(as_of: datetime, hours: int) -> list[str]:
    base = as_of.replace(minute=0, second=0, microsecond=0)
    return [isoformat_z(base + timedelta(hours=i)) for i in range(1, hours + 1)]


def select_forecast(rows: list, as_of: datetime, hours: int) -> list[dict]:
    """Return available next N hourly timestamps, never invent missing rows."""
    indexed = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            t = parse_datetime(row.get("for_time"))
        except RequestValidationError:
            continue
        if t.minute or t.second or t.microsecond:
            continue
        stamp = isoformat_z(t)
        if stamp in indexed:
            continue
        indexed[stamp] = {"for_time": stamp, **{f: finite_number(row.get(f)) for f in UNITS}}
        if "wind_from_deg" in row:
            angle = finite_number(row["wind_from_deg"])
            indexed[stamp]["wind_from_deg"] = angle if angle is not None and 0 <= angle <= 360 else None
    return [indexed[t] for t in forecast_slots(as_of, hours) if t in indexed]


def coverage_note(rows: list[dict], hours: int) -> str:
    notes = []
    if len(rows) < hours:
        notes.append(f"Получено {len(rows)} из {hours} часов прогноза.")
    missing = sum(row[key] is None for row in rows for key in UNITS)
    if missing:
        notes.append(f"Отсутствуют значения ({missing}); пропуски оставлены null.")
    return " ".join(notes)


def join_notes(*notes: str) -> str:
    return " ".join(s.strip() for s in notes if s and s.strip())
