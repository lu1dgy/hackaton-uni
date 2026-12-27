"""Atomic JSON persistence for offline use."""
from __future__ import annotations
import json
import re
from pathlib import Path
from typing import Any

class WeatherStorageError(Exception):
    pass

class JsonWeatherStorage:
    def __init__(self, directory: str | Path = "data/weather"):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _safe_id(value: str) -> str:
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("._")
        if not safe:
            raise WeatherStorageError("reservoir_id cannot be used as a filename")
        return safe

    def save(self, result: dict[str, Any]) -> Path:
        reservoir_id = result.get("request", {}).get("reservoir_id", "unknown")
        path = self.directory / f"{self._safe_id(str(reservoir_id))}_latest.json"
        temp_path = path.with_suffix(".json.tmp")
        try:
            temp_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            temp_path.replace(path)
        except OSError as exc:
            raise WeatherStorageError(f"Could not save weather data: {exc}") from exc
        return path

    def load(self, reservoir_id: str) -> dict[str, Any]:
        path = self.directory / f"{self._safe_id(reservoir_id)}_latest.json"
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise WeatherStorageError(f"No saved weather data for '{reservoir_id}'") from exc
        except (OSError, json.JSONDecodeError) as exc:
            raise WeatherStorageError(f"Could not read saved weather data: {exc}") from exc
