"""Atomic per-request snapshot history; no simulation data in the cache."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from .models import (WeatherError, identity, parse_datetime, canonical_request,
                     isoformat_z)


class WeatherStorageError(WeatherError):
    pass


class JsonWeatherStorage:
    def __init__(self, directory=None):
        if directory is None:
            root = os.environ.get("ALGADOC_CACHE_DIR") or "~/.cache/algadoc"
            directory = Path(root).expanduser() / "weather"
        self.directory = Path(directory)

    @staticmethod
    def _key(request):
        raw = json.dumps(identity(request), ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def save(self, result):
        request, weather = result["request"], result["weather"]
        if weather.get("mode") != "live" or not weather.get("forecast"):
            raise WeatherStorageError("Only non-empty live snapshots may be stored")
        stamp = parse_datetime(weather.get("available_at"))
        if stamp > parse_datetime(request["as_of"]):
            raise WeatherStorageError("Snapshot available_at is later than request as_of")
        record = {"request": canonical_request(request), "weather": weather}
        try:
            payload = json.dumps(record, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")
            folder = self.directory / self._key(request)
            folder.mkdir(parents=True, exist_ok=True)
            unique = hashlib.sha256(payload).hexdigest()
            path = folder / f"{stamp.strftime('%Y%m%dT%H%M%S')}-{unique}.json"
            with tempfile.NamedTemporaryFile(dir=folder, delete=False, suffix=".tmp") as temp:
                tmp = Path(temp.name)
                try:
                    temp.write(payload)
                    temp.flush()
                    os.fsync(temp.fileno())
                except BaseException:
                    tmp.unlink(missing_ok=True)
                    raise
            try:
                tmp.replace(path)
            finally:
                tmp.unlink(missing_ok=True)
            return path
        except (OSError, ValueError) as exc:
            raise WeatherStorageError("Could not persist weather snapshot") from exc

    def latest(self, request, cutoff):
        """Last successful original live snapshot available at/before cutoff."""
        try:
            paths = (self.directory / self._key(request)).glob("*.json")
            candidates = []
            for path in paths:
                record = json.loads(path.read_text(encoding="utf-8"))
                if identity(record["request"]) != identity(request):
                    raise WeatherStorageError("Snapshot identity mismatch")
                w = record["weather"]
                stamp = parse_datetime(w["available_at"])
                if w["mode"] != "live" or not w["forecast"]:
                    raise WeatherStorageError("Invalid cached snapshot mode or forecast")
                if stamp <= cutoff and stamp <= parse_datetime(record["request"]["as_of"]):
                    candidates.append((stamp, path.name, record))
            return max(candidates, key=lambda x: (x[0], x[1]))[2] if candidates else None
        except (OSError, ValueError, KeyError, TypeError, WeatherError) as exc:
            raise WeatherStorageError("Could not read weather snapshot history") from exc

    def load(self, reservoir_id):
        """Legacy ID-only offline access: refuse ambiguous coordinate/horizon keys."""
        try:
            requests = {}
            for path in self.directory.glob("*/*.json"):
                record = json.loads(path.read_text(encoding="utf-8"))
                q = record["request"]
                if q["reservoir_id"] == reservoir_id:
                    requests[self._key(q)] = q
            if len(requests) != 1:
                raise WeatherStorageError("No unique snapshot identity; use a complete request in archive mode")
            q = next(iter(requests.values()))
            from .models import utc_now
            record = self.latest(q, utc_now())
            if record is None:
                raise WeatherStorageError("No saved weather snapshot")
            record["weather"]["mode"] = "archive"
            record["weather"]["limitation"] = (
                f"Сохранённый снимок от {record['weather']['available_at']}. "
                + record["weather"].get("limitation", ""))
            return record
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise WeatherStorageError("Could not load saved weather snapshot") from exc
