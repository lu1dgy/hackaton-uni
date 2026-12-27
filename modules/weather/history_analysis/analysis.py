"""Consume the historical weather CSV without modifying it or live/risk modules."""
from __future__ import annotations

import calendar
import csv
import gzip
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from ..history.window_math import aggregate, prior_reference, FIELDS, SCALARS

HOUR = timedelta(hours=1)
WINDOWS = (24, 72, 168)
REQUIRED = {"reservoir_id", "site_id", "lat", "lon", "time_utc", "cell_lat",
            "cell_lon", "model", "retrieved_at", *FIELDS}
LIMITATION = ("ERA5 reanalysis retrieved after the historical event; retrospective "
              "context only, not a forecast available at that time, bloom prediction, "
              "water temperature, toxin or current-speed measurement.")


def utc(value):
    if not isinstance(value, str):
        raise ValueError("Expected an ISO timestamp with timezone")
    t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if t.utcoffset() is None:
        raise ValueError("Timestamp must include timezone")
    return t.astimezone(timezone.utc)


def stamp(t):
    return t.isoformat().replace("+00:00", "Z")


def boundary(event_time):
    if len(event_time) == 10:
        t = utc(event_time + "T00:00:00Z")
    else:
        t = utc(event_time)
    return t, t.replace(minute=0, second=0, microsecond=0)


def number(value, field):
    if value is None or not value.strip():
        return None
    x = float(value)
    if not math.isfinite(x):
        raise ValueError(f"Nonfinite {field}")
    if field in ("wind_m_s", "precip_mm", "shortwave_w_m2") and x < 0:
        raise ValueError(f"Negative {field}")
    if field == "wind_from_deg" and not 0 <= x <= 360:
        raise ValueError("Invalid wind direction")
    return x % 360 if field == "wind_from_deg" else x


def coords(lat, lon):
    pair = float(lat), float(lon)
    if not (-90 <= pair[0] <= 90 and -180 <= pair[1] <= 180):
        raise ValueError("Invalid coordinates")
    return pair


@dataclass(frozen=True)
class Hour:
    values: tuple
    retrieved_at: datetime


@dataclass
class Archive:
    reservoir_id: str
    site_id: str
    location: tuple
    cell: tuple
    model: str
    rows: dict
    _season_cache: dict = field(default_factory=dict, repr=False)
    _first_year: int = field(init=False, repr=False)

    def __post_init__(self):
        self._first_year = min(self.rows).year

    @classmethod
    def read(cls, path, *, reservoir_id, site_id):
        rows = {}
        identity = None
        with (gzip.open if str(path).endswith(".gz") else open)(path, mode="rt", encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            if not REQUIRED <= set(reader.fieldnames or ()):
                raise ValueError(f"Missing CSV columns: {sorted(REQUIRED - set(reader.fieldnames or ()))}")
            for line, r in enumerate(reader, 2):
                if (r["reservoir_id"], r["site_id"]) != (reservoir_id, site_id):
                    continue
                try:
                    location = coords(r["lat"], r["lon"])
                    cell = coords(r["cell_lat"], r["cell_lon"])
                    model = r["model"].strip().lower()
                    if model != "era5":
                        raise ValueError("Only ERA5 reanalysis is accepted")
                    key = location, cell, model
                    if identity is not None and key != identity:
                        raise ValueError("Site coordinates/model cell changed within one series")
                    identity = key
                    t = utc(r["time_utc"])
                    if t.minute or t.second or t.microsecond:
                        raise ValueError("Hourly timestamp is not aligned")
                    received = utc(r["retrieved_at"])
                    if received < t:
                        raise ValueError("Reanalysis receipt precedes the timestamp")
                    h = Hour(tuple(number(r[f], f) for f in FIELDS), received)
                    if t in rows and rows[t].values != h.values:
                        raise ValueError("Conflicting duplicate hour")
                    # Keep earliest documented receipt for identical repeated rows.
                    if t not in rows or h.retrieved_at < rows[t].retrieved_at:
                        rows[t] = h
                except (ValueError, TypeError, AttributeError, KeyError) as exc:
                    raise ValueError(f"CSV line {line}: {exc}") from exc
        if identity is None:
            raise ValueError("Requested site not found in archive")
        location, cell, model = identity
        return cls(reservoir_id, site_id, location, cell, model, rows)

    def window(self, end, hours):
        start = end - hours * HOUR
        rows = [self.rows[t] for i in range(hours) if (t := start + i * HOUR) in self.rows]
        agg = aggregate([dict(zip(FIELDS, r.values)) for r in rows], hours)
        return {"window_start": stamp(start), "window_end_exclusive": stamp(end),
                "window_hours": hours, "rows_present": len(rows), **agg,
                "retrieved_at_latest": stamp(max(r.retrieved_at for r in rows)) if rows else None}

    def seasonal_reference(self, end, hours, current):
        """Same UTC month/hour, strictly earlier complete monthly windows."""
        first = self._first_year
        ref = prior_reference(lambda t,h:self.window(t,h)["summary"], end, hours, first, self._season_cache)
        for field, r in ref.items():
            value=current[field]
            base=r["reference_median"]
            r["difference"]=round(value,6)-base if value is not None and base is not None else None
        return ref


def historical_context(archive, event_time, *, seasonal=True):
    """Event is a date (00 UTC) or offset-aware observation timestamp."""
    event, end = boundary(event_time)
    windows = []
    for hours in WINDOWS:
        w = archive.window(end, hours)
        if seasonal:
            w["seasonal_reference"] = archive.seasonal_reference(end, hours, w["summary"])
        windows.append(w)
    return {"kind": "retrospective_reanalysis", "reservoir_id": archive.reservoir_id,
            "site_id": archive.site_id, "lat": archive.location[0], "lon": archive.location[1],
            "cell_lat": archive.cell[0], "cell_lon": archive.cell[1], "model": archive.model,
            "event_at": stamp(event), "source": "Open-Meteo ERA5 reanalysis",
            "reference_method": ("median of each earlier year's fully covered month of daily windows in the same "
                                 "UTC month/hour, then median across years; equal weight per year"
                                 if seasonal else None),
            "windows": windows, "limitation": LIMITATION}


def attach_to_assessment(archive, assessment, *, event_time, seasonal=True):
    """Enrich an existing team envelope without modifying request/weather/water/risk."""
    q = assessment["request"]
    t, _ = boundary(event_time)
    if q["reservoir_id"] != archive.reservoir_id or coords(q["lat"], q["lon"]) != archive.location:
        raise ValueError("Assessment coordinates/ID do not match historical site")
    if t > utc(q["as_of"]):
        raise ValueError("Historical event is after assessment as_of")
    if "historical_weather" in assessment:
        raise ValueError("Assessment already has historical_weather")
    return {**assessment, "historical_weather": historical_context(archive, event_time, seasonal=seasonal)}
