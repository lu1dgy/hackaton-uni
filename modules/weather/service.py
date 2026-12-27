"""AlgaDoc request -> weather API with explicit live/archive/simulation modes."""
from __future__ import annotations

from datetime import timedelta
from .models import (RequestValidationError, WeatherProviderError, canonical_request,
                     identity, isoformat_z, parse_datetime, utc_now, select_forecast,
                     coverage_note, join_notes)
from .storage import JsonWeatherStorage, WeatherStorageError
from .providers.open_meteo import OpenMeteoProvider

LIMITATION = "Прогноз погоды; наблюдений метеостанций нет. Не измерение качества воды или токсинов."


class WeatherService:
    def __init__(self, provider=None, storage=None, *, clock=utc_now,
                 cache_ttl_seconds=900, fallback_max_age_seconds=21600):
        if not 0 <= cache_ttl_seconds <= fallback_max_age_seconds:
            raise ValueError("Invalid cache freshness configuration")
        self.clock = clock
        self.provider = provider if provider is not None else OpenMeteoProvider(clock=clock)
        self.storage = storage if storage is not None else JsonWeatherStorage()
        self.ttl = timedelta(seconds=cache_ttl_seconds)
        self.fallback_age = timedelta(seconds=fallback_max_age_seconds)

    def _now(self):
        return parse_datetime(isoformat_z(self.clock()))

    @staticmethod
    def _empty(mode, available_at, reason):
        return {"mode": mode, "source": "Open-Meteo", "available_at": available_at,
                "issued_at": None, "forecast": [], "observations": [],
                "limitation": join_notes(reason, LIMITATION)}

    @staticmethod
    def _render(snapshot, request, mode, cutoff, note=""):
        q, w = snapshot["request"], snapshot["weather"]
        if identity(q) != identity(request):
            raise RequestValidationError("Snapshot does not match reservoir ID, coordinates and horizon")
        if w.get("mode") not in ("live", "archive", "simulation"):
            raise RequestValidationError("Invalid snapshot mode")
        if (w["mode"] == "simulation") != (mode == "simulation"):
            raise RequestValidationError("Simulation cannot be mixed with real data")
        available = parse_datetime(w["available_at"], "available_at")
        if available > cutoff:
            raise RequestValidationError("Snapshot was not available at as_of")
        issued = w.get("issued_at")
        if issued is not None:
            issued = parse_datetime(issued, "issued_at")
            if issued > available:
                raise RequestValidationError("issued_at later than available_at")
            issued = isoformat_z(issued)
        if not isinstance(w.get("forecast"), list):
            raise RequestValidationError("Snapshot forecast must be an array")
        rows = select_forecast(w["forecast"], cutoff, request["horizon_hours"])
        # Station observations are optional; currently never generated. If an
        # external fixture carries them, only retain those already observable.
        observations = []
        for o in w.get("observations", []):
            if isinstance(o, dict) and o.get("observed_at") and parse_datetime(o["observed_at"]) <= cutoff:
                if not o.get("available_at") or parse_datetime(o["available_at"]) <= cutoff:
                    observations.append(o)
        return {"mode": mode, "source": w["source"], "available_at": isoformat_z(available),
                "issued_at": issued, "forecast": rows, "observations": observations,
                "limitation": join_notes(note, w.get("limitation", ""),
                                         coverage_note(rows, request["horizon_hours"]),
                                         LIMITATION if mode != "simulation" and LIMITATION not in w.get("limitation", "") else "")}

    def _record(self, request, mode, snapshot, save):
        q = canonical_request(request)
        asof = parse_datetime(q["as_of"])
        now = self._now()
        if asof > now and mode != "simulation":
            raise RequestValidationError("as_of cannot be in the future for real data")
        if mode == "auto":
            # An old evaluation is historical, never silently replaced by today.
            mode = "archive" if now - asof > self.ttl else "live"
        if mode not in ("live", "archive", "simulation"):
            raise RequestValidationError("mode must be auto, live, archive or simulation")
        if mode == "simulation":
            if snapshot is None or snapshot.get("weather", {}).get("mode") != "simulation":
                raise RequestValidationError("Simulation requires an explicitly marked simulation snapshot")
            w = self._render(snapshot, q, "simulation", asof, "Учебные данные; не реальный прогноз.")
            return {"request": q, "weather": w}
        if mode == "archive":
            try:
                record = snapshot if snapshot is not None else self.storage.latest(q, asof)
                w = (self._render(record, q, "archive", asof,
                     f"Сохранённый снимок от {record['weather']['available_at']}.")
                     if record else self._empty("archive", None, "Нет снимка, доступного на момент as_of."))
            except WeatherStorageError:
                w = self._empty("archive", None, "Не удалось прочитать историю снимков.")
            return {"request": q, "weather": w}
        if snapshot is not None:
            raise RequestValidationError("Explicit snapshots require archive or simulation mode")
        if q["reservoir_id"] == "demo-01":
            raise RequestValidationError("demo-01 is reserved for simulation")
        if now - asof > self.ttl:
            raise RequestValidationError("Historical as_of requires archive mode; use a current timestamp for live")

        cache = None
        cache_note = ""
        try:
            cache = self.storage.latest(q, now)
        except WeatherStorageError:
            cache_note = "Не удалось прочитать кэш."
        if cache:
            age = now - parse_datetime(cache["weather"]["available_at"])
            if age <= self.ttl:
                w = self._render(cache, q, "live", now,
                                  f"Свежий кэш, возраст {int(age.total_seconds())} с.")
                if len(w["forecast"]) == q["horizon_hours"]:
                    return {"request": {**q, "as_of": isoformat_z(now)}, "weather": w}

        try:
            data = self.provider.get_forecast(q["lat"], q["lon"], now, q["horizon_hours"])
            end = self._now()
            receipt = parse_datetime(data["available_at"])
            if not now <= receipt <= end:
                raise WeatherProviderError("Invalid provider receipt timestamp")
            rows = select_forecast(data["forecast"], end, q["horizon_hours"])
            if not rows:
                raise WeatherProviderError("Open-Meteo returned no future hourly forecast")
            weather = {"mode": "live", "source": "Open-Meteo",
                       "available_at": isoformat_z(receipt), "issued_at": None,
                       "forecast": rows, "observations": [],
                       "limitation": join_notes(LIMITATION, coverage_note(rows, q["horizon_hours"]), cache_note)}
            result = {"request": {**q, "as_of": isoformat_z(end)}, "weather": weather}
            if save:
                try:
                    self.storage.save(result)
                except WeatherStorageError:
                    weather["limitation"] = join_notes(weather["limitation"], "Сохранение кэша не удалось.")
            return result
        except (WeatherProviderError, KeyError, TypeError, RequestValidationError) as exc:
            end = self._now()
            # No fabricated data on error. Retain original availability if fallback
            # is usable; elapsed age is visible and archive mode is explicit.
            note = f"Прогноз Open-Meteo недоступен ({exc if isinstance(exc, WeatherProviderError) else type(exc).__name__})."
            weather = self._empty("live", isoformat_z(end), join_notes(note, cache_note))
            if cache:
                age = end - parse_datetime(cache["weather"]["available_at"])
                if age <= self.fallback_age:
                    fallback = self._render(cache, q, "archive", end,
                                join_notes(note, f"Последний сохранённый прогноз: возраст {int(age.total_seconds())} с."))
                    if fallback["forecast"]:
                        weather = fallback
                if not weather["forecast"]:
                    weather["limitation"] = join_notes(weather["limitation"],
                        f"Последний сохранённый снимок: возраст {int(age.total_seconds())} с; не пригоден для текущего горизонта.")
            return {"request": {**q, "as_of": isoformat_z(end)}, "weather": weather}

    def fetch(self, request, save=True, *, mode="auto", snapshot=None):
        """Return only weather; caller finalizes common live as_of after both modules."""
        return self._record(request, mode, snapshot, save)["weather"]

    def fetch_result(self, request, save=True, *, mode="auto", snapshot=None):
        """Standalone envelope; live as_of finalized at completion (per team script)."""
        return self._record(request, mode, snapshot, save)

    def load_saved(self, reservoir_id):
        return self.storage.load(reservoir_id)
