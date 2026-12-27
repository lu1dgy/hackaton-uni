"""Отбор по времени и полноте. Решения о срочности здесь не принимаются."""
from datetime import datetime, timedelta
from math import isfinite
from .schemas import FIELDS


def timestamp(value):
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError("Ожидается время ISO 8601 с Z")
    return datetime.fromisoformat(value)


def number(value):
    return type(value) in (int, float) and isfinite(value)


def validate_request(request):
    if not isinstance(request.get("reservoir_id"), str) or not request["reservoir_id"].strip():
        raise ValueError("Нет reservoir_id")
    for key, limit in (("lat", 90), ("lon", 180)):
        if not number(request.get(key)) or abs(request[key]) > limit:
            raise ValueError(f"Неверное поле {key}")
    hours = request.get("horizon_hours")
    if type(hours) is not int or hours <= 0:
        raise ValueError("horizon_hours должен быть положительным целым числом")
    now = timestamp(request["as_of"])
    return now, now + timedelta(hours=hours)


def available(block, now):
    return bool(block.get("available_at")) and timestamp(block["available_at"]) <= now


def weather_summary(block, now, end, settings):
    rows = {}
    issues = []
    issued = block.get("issued_at")
    limit = settings["max_forecast_age_hours"]
    if not available(block, now) or (issued and timestamp(issued) > now):
        issues.append("Прогноз недоступен на момент оценки.")
    elif limit is not None and now - timestamp(issued or block["available_at"]) > timedelta(hours=limit):
        issues.append("Прогноз устарел.")
    else:
        for row in block.get("forecast") or []:
            t = timestamp(row["for_time"])
            if now < t <= end and t.minute == t.second == t.microsecond == 0:
                rows[t] = row
    counts = {k: sum(number(r.get(k)) for r in rows.values()) for k in FIELDS}
    full = sum(all(number(r.get(k)) for k in FIELDS) for r in rows.values())
    expected = int((end - now).total_seconds() / 3600)
    if full < expected:
        issues.append(f"Полные погодные данные за {full} из {expected} ч.")
    values = {k: [r[k] for r in rows.values() if number(r.get(k))] for k in FIELDS}
    summary = {k: round(sum(v) if k == "precip_mm" else sum(v)/len(v), 3) if v else None
               for k, v in values.items()}
    return {"summary": summary, "hours": len(rows), "complete_hours": full, "expected_hours": expected,
            "present_by_field": counts, "issues": issues}


def water_summary(block, now, settings):
    selected = {}
    issues = []
    if not available(block, now):
        return [], ["Наблюдения воды недоступны на момент оценки."]
    limit = settings["max_observation_age_hours"]
    for obs in block.get("observations") or []:
        if "available_at" in obs and not available(obs, now):
            continue
        if not obs.get("observed_at"):
            continue
        t = timestamp(obs["observed_at"])
        if t > now:
            continue
        if block.get("mode") == "simulation" and obs.get("metric") == "surface_change":
            if obs.get("unit") != "category" or obs.get("value") not in ("no_change", "change_detected"):
                continue
        else:
            pixels = obs.get("valid_pixels")
            if (obs.get("metric") != "ndci" or obs.get("unit") != "1"
                    or not number(obs.get("value")) or abs(obs["value"]) > 1 or type(pixels) is not int
                    or obs.get("total_pixels") != settings["total_pixels"]
                    or not settings["min_valid_pixels"] <= pixels <= settings["total_pixels"]):
                continue
        day = t.date()
        if day not in selected or t > selected[day][0]:
            selected[day] = (t, obs)
    samples = []
    for t, obs in sorted(selected.values(), reverse=True)[:2]:
        samples.append({"observed_at": obs["observed_at"], "metric": obs["metric"],
                        "value": obs["value"], "age_hours": round((now-t).total_seconds()/3600, 2),
                        "scene_id": obs.get("scene_id"), "valid_pixels": obs.get("valid_pixels")})
    if not samples:
        issues.append("Нет пригодного наблюдения воды.")
    elif samples[0]["metric"] == "ndci":
        latest = timestamp(samples[0]["observed_at"])
        if limit is not None and now - latest >= timedelta(hours=limit):
            return [], [f"Последний снимок устарел ({samples[0]['age_hours']} ч)."]
        if len(samples) == 2:
            gap = latest - timestamp(samples[1]["observed_at"])
            if samples[1]["metric"] != "ndci" or gap > timedelta(hours=settings["max_pair_gap_hours"]):
                samples.pop()
                issues.append("Второе наблюдение не подходит для сравнения.")
    if len(samples) == 1 and samples[0]["metric"] == "ndci":
        issues.append("Доступен один снимок. Сравнение по датам невозможно.")
    return samples, list(dict.fromkeys(issues))
