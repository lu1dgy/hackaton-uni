"""AlgaDoc providers. Keep live assessments separate from saved forecasts."""
import importlib
import inspect
import json
import os
import re
import runpy
import subprocess
import sys
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl

PROJECT = Path(__file__).resolve().parent.parent.parent
INPUTS = PROJECT / "tasks" / "fetch_inputs.py"
TIMEOUT = {"weather": 23, "water": 90, "risk": 10}
TTL = {"weather": 600, "water": 1800}
SLOTS = {"weather": 3, "water": 2}
CACHE = OrderedDict()
PENDING = {}
LOCK = threading.Lock()
ASSESSMENTS = threading.BoundedSemaphore(2)
STORE = None  # Assigned by serve_depth at startup.


def provider(kind):
    """Read only trusted local configuration. Never resolve Python code from an HTTP field."""
    configured = os.environ.get("ALGADOC_" + kind.upper() + "_PROVIDER", "")
    if configured.lower() == "off":
        return None
    if configured:
        filename, _, function = configured.partition(":")
        path = PROJECT / Path(filename).expanduser()
    else:
        path = PROJECT / "modules" / kind / "provider.py"
        function = kind
        if not path.is_file() and kind in TTL:
            path = INPUTS
    return (path.resolve(), function or kind) if path.is_file() else None


def status():
    weather, water, risk = (provider(k) is not None for k in ("weather", "water", "risk"))
    return dict(enabled=weather or water, weather=weather, water=water, risk=risk and weather and water,
                integration=3)


def timestamp():
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def utc(value):
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError
    date = datetime.fromisoformat(value)
    if date.tzinfo is None:
        raise ValueError
    return date


def point(query, require_id):
    if len(query) > 1024:
        raise ValueError
    pairs = parse_qsl(query, strict_parsing=True, max_num_fields=3, keep_blank_values=True)
    fields = dict(pairs)
    if (len(pairs) != len(fields) or not {"lat", "lon"} <= fields.keys()
            or fields.keys() - {"lat", "lon", "reservoir_id"}
            or any("_" in fields[k] for k in ("lat", "lon"))):
        raise ValueError
    lat, lon = float(fields["lat"]), float(fields["lon"])
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError
    site = fields.get("reservoir_id", "" if require_id else f"point@{lat},{lon}")
    if not site.strip() or len(site) > 128 or not site.isprintable() or site == "demo-01":
        raise ValueError
    return dict(lat=lat, lon=lon, reservoir_id=site, as_of=timestamp(), horizon_hours=24)


def unavailable(kind, req, reason):
    block = dict(mode="live", lat=req["lat"], lon=req["lon"], available_at=None, observations=[],
                 source="Copernicus Sentinel-2 L2A · Earth Search C1", limitation=reason, error=reason)
    if kind == "weather":
        block.update(source="Open-Meteo", issued_at=None, forecast=[])
    if provider(kind) != (INPUTS, kind):
        block["source"] = "Local " + kind + " provider"
    return block


def invoke(kind, payload):
    # A Sentinel query can open many remote rasters. A child process bounds the
    # entire operation, including native GDAL calls. Import paths stay local.
    env = os.environ.copy()
    if STORE:
        env["ALGADOC_CACHE_DIR"] = str(STORE.path.parent)
    result = subprocess.run(
        [sys.executable, "-B", str(Path(__file__).resolve()), kind],
        input=json.dumps(payload, allow_nan=False), capture_output=True,
        encoding="utf-8", check=True, timeout=TIMEOUT[kind], env=env,
    )
    block = json.loads(result.stdout)
    if not isinstance(block, dict) or not acceptable_mode(kind, block):
        raise ValueError
    return block


def acceptable_mode(kind, block):
    return block.get("mode") == "live" or (kind == "weather" and block.get("mode") == "archive")


def water_diagnostics(block):
    """Validate Robert's optional diagnostics without guessing from localized prose."""
    if "source_status" not in block:
        if block.get("empty_reason") or block.get("errors"):
            raise ValueError("Incomplete water source diagnostics")
        return
    state, reason = block["source_status"], block.get("empty_reason")
    rows, errors = block["observations"], block.get("errors")
    if not isinstance(errors, list) or any(
            not isinstance(e, dict) or e.get("stage") not in ("search", "scene")
            or not isinstance(e.get("code"), str) or not e["code"].strip()
            or (e.get("scene_id") is not None and not isinstance(e["scene_id"], str))
            for e in errors):
        raise ValueError("Invalid source errors")
    if state == "available":
        valid = not errors and (reason is None if rows else reason in ("no_scenes", "filtered_out"))
    elif state == "unavailable":
        valid = not rows and reason is None and errors and all(e["stage"] == "search" for e in errors)
    elif state == "degraded":
        valid = (errors and all(e["stage"] == "scene" for e in errors)
                 and (reason is None if rows else reason == "read_errors"))
    else:
        valid = False
    if not valid:
        raise ValueError("Inconsistent water source diagnostics")


def validate(kind, req, block, now):
    if (not acceptable_mode(kind, block) or not isinstance(block.get("source"), str)
            or not block["source"] or not isinstance(block["limitation"], str)
            or not isinstance(block.get("observations", []), list)):
        raise ValueError
    if any(k in block and req[k] != block[k] for k in ("lat", "lon", "reservoir_id")):
        raise ValueError
    available = utc(block["available_at"])
    if available > now:
        raise ValueError
    for row in block.get("observations", []):
        received = utc(row.get("available_at", block["available_at"]))
        if utc(row["observed_at"]) > received or received > now:
            raise ValueError
    if kind == "water":
        rows = block["observations"]
        water_diagnostics(block)
        if not all(isinstance(row.get("metric"), str) and row["metric"]
                   and isinstance(row.get("unit"), str)
                   and (row.get("scene_id") is None or isinstance(row["scene_id"], str))
                   and type(row["value"]) in (int, float, type(None)) for row in rows):
            raise ValueError
        rows.sort(key=lambda row: utc(row["observed_at"]), reverse=True)
    else:
        if block.get("issued_at") is not None and utc(block["issued_at"]) > now:
            raise ValueError
        if not isinstance(block["forecast"], list):
            raise ValueError
        for row in block["forecast"]:
            utc(row["for_time"])  # Forecast targets are allowed to be in the future.
            for key in ("available_at", "issued_at"):
                if row.get(key) is not None and utc(row[key]) > now:
                    raise ValueError


PROVIDER_ERRORS = (OSError, subprocess.CalledProcessError, ValueError, KeyError, TypeError, AttributeError)


def fetch(kind, req):
    try:
        block = invoke(kind, req)
        validate(kind, req, block, datetime.now(UTC))
        block.update(lat=req["lat"], lon=req["lon"], reservoir_id=req["reservoir_id"])
        rows = block["forecast" if kind == "weather" else "observations"]
        # A failed check must never be cached as a successful empty search or
        # turn a subscription into a new Unknown assessment.
        if kind == "water" and not rows and block.get("source_status") in ("unavailable", "degraded"):
            failure = ("Earth Search is unavailable. The scene search could not be completed."
                       if block["source_status"] == "unavailable" else
                       "Earth Search found scenes, but reading failed. No usable sample was recovered.")
            return 502, dict(block, error=failure, source_unavailable=True)
        # The fallback catches upstream exceptions internally. Keep its original
        # limitation and distinguish read errors from a valid empty water search.
        if block.get("error") or (not rows and (
                kind == "weather" or "Не удалось прочитать" in block["limitation"])):
            return 502, dict(block, error="The observation source could not provide data.",
                             source_unavailable=True)
        return 200, block
    except subprocess.TimeoutExpired:
        return 504, unavailable(kind, req, "The observation request timed out.")
    except (OSError, subprocess.CalledProcessError):
        return 502, dict(unavailable(kind, req, "Observation source unavailable."),
                         source_unavailable=True)
    except PROVIDER_ERRORS:
        return 502, unavailable(kind, req, "Invalid observation response.")


def input_block(kind, req):
    selected = provider(kind)
    if selected is None:
        return 503, unavailable(kind, req, "The live observation module is not installed.")
    path, function = selected
    identity = [str(path), path.stat().st_mtime_ns, function, req["lat"], req["lon"],
                req["reservoir_id"], req["horizon_hours"]]
    if kind == "water":
        # Invalidate cached HTTP 200s produced before outage detection.
        identity.append("water-diagnostics-v1")
    if kind == "weather":
        # A request still in flight when the hour changes must not supply
        # the previous window to a caller asking for the new one.
        identity.append(utc(req["as_of"]).strftime("%Y-%m-%dT%H"))
    key = json.dumps(identity)
    if STORE:
        cached = STORE.get(kind, key)
        if cached is not None:
            return 200, cached
    token = kind, key
    with LOCK:
        item = CACHE.get(token)
        if item and time.monotonic() < item[0]:
            CACHE.move_to_end(token)
            return item[1]
        pending = PENDING.get(token)
        if pending is None:
            if sum(k[0] == kind for k in PENDING) >= SLOTS[kind]:
                return 429, unavailable(kind, req, "Too many lookups. Try again shortly.")
            PENDING[token] = Future()
    if pending is not None:
        try:
            return pending.result(timeout=TIMEOUT[kind]+2)
        except TimeoutError:
            return 504, unavailable(kind, req, "The observation request timed out.")

    response = 502, unavailable(kind, req, "Observation source unavailable.")
    try:
        response = fetch(kind, req)
        fresh = response[0] == 200 and response[1].get("mode") == "live"
        ttl = TTL[kind] if fresh else 15
        if fresh and kind == "water" and response[1].get("source_status") == "degraded":
            ttl = min(ttl, 300)
        if kind == "weather":
            ttl = min(ttl, 3600 - time.time() % 3600)
            # A hit in the weather module's cache retains its original age.
            # Wrapping that response in SQLite cannot grant it a second TTL.
            if response[0] == 200:
                age = (datetime.now(UTC) - utc(response[1]["available_at"])).total_seconds()
                ttl = min(ttl, max(0, (900 if fresh else 21600) - age))
        if STORE and fresh:
            STORE.put(kind, key, response[1], ttl)
        # Cover readers that missed the SQLite write just before acquiring
        # LOCK. Failures and archive fallbacks stay in memory only.
        with LOCK:
            CACHE[token] = time.monotonic() + ttl, response
            CACHE.move_to_end(token)
            if len(CACHE) > 128:
                CACHE.popitem(last=False)
        return response
    finally:
        with LOCK:
            PENDING.pop(token).set_result(response)


def assessment(req, *, include_inputs=False):
    if not status()["risk"]:
        return 503, dict(error="No live risk provider configured.")
    # Share only concurrent requests for this exact point. Completed decisions
    # are never cached here, so the next assessment gets a fresh cutoff.
    token = ("risk", include_inputs, req["reservoir_id"], req["lat"], req["lon"], req["horizon_hours"],
             utc(req["as_of"]).replace(minute=0, second=0, microsecond=0))
    with LOCK:
        pending = PENDING.get(token)
        if pending is None:
            PENDING[token] = Future()
    if pending is not None:
        # Inputs run in parallel. Allow one forecast refresh on an hour rollover.
        timeout = max(TIMEOUT["water"], TIMEOUT["weather"]) + TIMEOUT["weather"] + TIMEOUT["risk"] + 6
        try:
            return pending.result(timeout=timeout)
        except TimeoutError:
            return 504, dict(error="Assessment timed out.")

    response = 502, dict(error="Assessment unavailable.")
    try:
        response = _assess(req, include_inputs=include_inputs)
        return response
    finally:
        with LOCK:
            PENDING.pop(token).set_result(response)


def _weather_outage(code, block):
    # Invalid coordinates, dates or schemas also return 502. Never silently
    # accept those as a missing forecast.
    return code == 504 or (code == 502 and block.get("source_unavailable") is True)


def _assess(req, *, include_inputs=False):
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            inputs = {k: pool.submit(input_block, k, req) for k in ("weather", "water")}
            blocks = {}
            for kind, job in inputs.items():
                code, block = job.result()
                if kind == "weather" and _weather_outage(code, block):
                    continue
                if code != 200:
                    if kind == "water" and block.get("source_status") in ("unavailable", "degraded"):
                        return code, {k: block[k] for k in (
                            "error", "source_status", "empty_reason", "errors", "source_unavailable",
                            "lat", "lon", "reservoir_id") if k in block}
                    return code, dict(error=f"Missing {kind} input for assessment.")
                blocks[kind] = block
        # A long satellite lookup can cross the UTC hour. Re-fetch the forecast
        # so that its first slot is still in the future at assessment time.
        first = blocks.get("weather", {}).get("forecast", [])[:1]
        if first and utc(first[0]["for_time"]) <= datetime.now(UTC):
            code, block = input_block("weather", dict(req, as_of=timestamp()))
            if _weather_outage(code, block):
                blocks.pop("weather")
            elif code != 200:
                return code, dict(error="Could not refresh weather at the UTC hour boundary.")
            else:
                blocks["weather"] = block
        # An old forecast is useful for display only. The model can still
        # assess live water and report zero coverage for current weather.
        weather = blocks.get("weather")
        weather_mode = weather["mode"] if weather else "unavailable"
        if not ASSESSMENTS.acquire(timeout=2):
            return 429, dict(error="Too many assessment requests.")
        try:
            request = dict(req, as_of=timestamp())
            for kind, block in blocks.items():
                validate(kind, request, block, utc(request["as_of"]))
            inputs = dict(request=request, water=blocks["water"],
                          weather=weather if weather_mode == "live" else None)
            risk = invoke("risk", inputs)
        finally:
            ASSESSMENTS.release()
        unknown = risk.get("status") == "unknown"
        expiry = utc(risk["valid_until"])
        assessed = utc(request["as_of"])
        if (risk.get("error") or risk["status"] not in ("routine", "watch", "priority", "unknown")
                or not isinstance(risk["reasons"], list) or not risk["reasons"]
                or not all(isinstance(x, str) and x.strip() for x in risk["reasons"])
                or not isinstance(risk["limitation"], str) or not isinstance(risk["action_id"], str)
                or not risk["action_id"].strip()
                or (expiry != assessed if unknown else expiry <= max(assessed, datetime.now(UTC)))
                or any(k in risk and risk[k] != request[k] for k in ("lat", "lon", "reservoir_id", "as_of"))
                or (risk["status"] != "unknown" and not any(
                    row["value"] is not None for row in blocks["water"]["observations"]))):
            raise ValueError
        # A refusal to assess has no positive validity interval. Keep its
        # actual timestamp and schedule a retry independently of validity.
        if unknown:
            risk["recheck_at"] = (assessed + timedelta(seconds=TTL["weather"])).isoformat().replace("+00:00", "Z")
        card = dict(risk, **request, weather_mode=weather_mode,
                    input_times={"weather": weather["available_at"] if weather else None,
                                 "water": blocks["water"]["available_at"]})
        if include_inputs:
            # Serverless requests can hit different caches. Return exactly the validated
            # readings used above, including the replacement forecast on an hour rollover.
            card["inputs"] = {k: dict(v, limitation=_source_note(v["limitation"]))
                              for k, v in blocks.items()}
        return 200, card
    except subprocess.TimeoutExpired:
        return 504, dict(error="Risk provider timed out.")
    except PROVIDER_ERRORS:
        return 502, dict(error="Risk provider unavailable or invalid output.")


def _source_note(note):
    """Localize provider and legacy cache messages after checking for source failures."""
    translations = {
        "Прогноз погоды; наблюдений метеостанций нет. Не измерение качества воды или токсинов.":
            "Model forecast. No station readings or water quality measurements.",
        "Прогноз Open-Meteo недоступен": "Open-Meteo forecast unavailable",
        "Часть значений отсутствует.": "Some forecast values are missing.",
        "Не удалось прочитать кэш.": "Could not read the forecast cache.",
        "Сохранение кэша не удалось.": "Could not save the forecast.",
        "Сохранённый снимок от": "Forecast saved at",
        "Нет снимка, доступного на момент as_of.": "No forecast was available at the requested time.",
        "Не удалось прочитать историю снимков.": "Could not read the forecast archive.",
        "NDCI, медиана на участке 100 × 100 м у точки. Не характеризует весь водоём и не подтверждает цветение.":
            "NDCI is the median for a 100 × 100 m area at this point. It cannot describe the entire lake or confirm a bloom.",
        "NDCI рассчитан для участка 100 × 100 м. Не подтверждает цветение или наличие токсинов.":
            "NDCI covers a 100 × 100 m patch. It cannot confirm a bloom or the presence of toxins.",
        "Доступно только одно наблюдение.": "Only one observation is available.",
        "Нет пригодных наблюдений на момент оценки.": "No usable samples at the assessment time.",
        "За 45 дней не найден пригодный участок воды в доступных снимках.": "No usable samples in the last 45 days.",
        "Нет пригодных наблюдений за 45 дней.": "No usable samples in the last 45 days.",
    }
    for old, new in translations.items():
        note = note.replace(old, new)
    note = re.sub(r"Не удалось прочитать часть данных \((\d+), ([^)]*)\)\.", r"Unreadable records · \1 (\2).", note)
    note = re.sub(r"Получено (\d+) из (\d+) часов прогноза\.", r"Forecast available for \1 of \2 hours.", note)
    note = re.sub(r"Отсутствуют значения \((\d+)\); пропуски оставлены null\.", r"Missing forecast values · \1.", note)
    note = re.sub(r"Свежий кэш, возраст (\d+) с\.", r"Cached forecast, \1 seconds old.", note)
    note = re.sub(r"Последний сохранённый прогноз: возраст (\d+) с\.", r"Saved forecast, \1 seconds old.", note)
    return re.sub(r"Последний сохранённый снимок: возраст (\d+) с; не пригоден для текущего горизонта\.",
                  r"The saved forecast is \1 seconds old and cannot cover this period.", note)


def _quality_notes(card, quality):
    """Use the model's English findings for the same check, without recomputing risk."""
    messages = []
    for note in quality["limitations"]:
        if note == "Прогноз недоступен на момент оценки.":
            messages.append("No forecast at the assessment time.")
        elif note == "Прогноз устарел.":
            messages.append("The forecast is out of date.")
        elif note.startswith("Полные погодные данные за "):
            messages.append(re.sub(r"Полные погодные данные за (\d+) из (\d+) ч\.",
                                   r"Complete weather data for \1 of \2 hours.", note))
        elif note.startswith("Пропуски по часам"):
            names = {"air_temp_c": "air temperature", "wind_m_s": "wind",
                     "precip_mm": "precipitation", "shortwave_w_m2": "solar radiation"}
            messages.append("Missing hours · " + ", ".join(
                f"{names.get(k, k)} ({v})" for k, v in quality["missing_hours"].items()) + ".")
        elif note.startswith("Последнее наблюдение старше "):
            messages.append(re.sub(r"Последнее наблюдение старше ([\d.]+) ч\.",
                                   r"The latest observation is over \1 h old.", note))
        elif re.search("[А-Яа-яЁё]", note):
            messages.extend(card["reasons"])
        else:
            messages.append(note)
    return list(dict.fromkeys(messages))


def lookup(kind, query, *, include_inputs=False):
    try:
        req = point(query, require_id=kind == "risk")
    except ValueError:
        return 400, dict(error="Expected lat, lon in WGS84 and a reservoir_id for risk.")
    if kind == "history":
        return 200, dict(observations=STORE.history(req["lat"], req["lon"]) if STORE else [])
    if kind == "risk":
        code, result = assessment(req, include_inputs=include_inputs)
        quality = result.get("data_quality")
        if isinstance(quality, dict) and quality.get("limitations"):
            result = dict(result, data_quality=dict(quality, limitations=_quality_notes(result, quality)))
        return code, result
    code, result = input_block(kind, req)
    return code, dict(result, limitation=_source_note(result["limitation"]))


if __name__ == "__main__":
    kind = sys.argv[1]
    if kind not in TIMEOUT:
        raise ValueError("Unknown observation type")
    path, function = provider(kind)
    sys.path.insert(0, str(PROJECT))
    if path == PROJECT / "modules" / kind / "provider.py":
        callback = getattr(importlib.import_module(f"modules.{kind}.provider"), function)
    else:
        sys.path.insert(0, str(path.parent))
        callback = runpy.run_path(str(path))[function]
    payload = json.load(sys.stdin)
    if kind == "risk" and len(inspect.signature(callback).parameters) == 3:
        result = callback(payload["request"], payload["weather"], payload["water"])
    else:
        result = callback(payload)
    if isinstance(result, dict) and kind in result and "mode" not in result:
        result = result[kind]
    print(json.dumps(result, allow_nan=False))
