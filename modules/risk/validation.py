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


def observation_issue(obs, settings, simulation):
    if simulation and obs.get("metric") == "surface_change":
        if obs.get("unit") != "category" or obs.get("value") not in ("no_change", "change_detected"):
            return "В симуляции неверно указана категория изменения поверхности."
        return None
    if obs.get("metric") != "ndci":
        return "В наблюдении нет показателя NDCI."
    if obs.get("unit") != "1":
        return "Для NDCI нужна единица измерения «1»."
    if not number(obs.get("value")) or abs(obs["value"]) > 1:
        return "Значение NDCI должно быть числом от −1 до 1."
    pixels = obs.get("valid_pixels")
    total = settings["total_pixels"]
    minimum = settings["min_valid_pixels"]
    if obs.get("total_pixels") != total:
        return f"Для расчёта нужен участок из {total} пикселей."
    if type(pixels) is not int or not 0 <= pixels <= total:
        return f"Число пригодных пикселей должно быть целым от 0 до {total}."
    if pixels < minimum:
        return f"Пригодных пикселей только {pixels} из {total}. Нужно минимум {minimum}."
    return None


def water_summary(block, now, settings):
    if not block:
        return [], ["Данные о воде не поступили. Одного прогноза погоды для оценки недостаточно."]
    if not block.get("available_at"):
        return [], ["Не указано, когда стали доступны данные о воде."]
    if not available(block, now):
        return [], ["Данные о воде стали доступны позже момента оценки."]
    observations = block.get("observations") or []
    if not observations:
        issues = ["Нет пригодного наблюдения воды для выбранной точки."]
        detail = block.get("limitation")
        if isinstance(detail, str) and detail.strip():
            issues.append(detail.strip())
        return [], issues

    selected = {}
    rejected = []
    same_day = False
    for obs in observations:
        if "available_at" in obs and not available(obs, now):
            rejected.append("Снимок стал доступен позже момента оценки." if obs.get("available_at")
                            else "Не указано время доступности снимка.")
            continue
        if not obs.get("observed_at"):
            rejected.append("У снимка не указано время съёмки.")
            continue
        t = timestamp(obs["observed_at"])
        if t > now:
            rejected.append("Время съёмки позже момента оценки.")
            continue
        issue = observation_issue(obs, settings, block.get("mode") == "simulation")
        if issue:
            rejected.append(issue)
            continue
        day = t.date()
        if day in selected:
            same_day = True
        if day not in selected or t > selected[day][0]:
            selected[day] = (t, obs)
    rejected = list(dict.fromkeys(rejected))
    if not selected:
        return [], rejected

    samples = []
    for t, obs in sorted(selected.values(), reverse=True)[:2]:
        samples.append({"observed_at": obs["observed_at"], "metric": obs["metric"],
                        "value": obs["value"], "age_hours": round((now-t).total_seconds()/3600, 2),
                        "scene_id": obs.get("scene_id"), "valid_pixels": obs.get("valid_pixels")})
    if samples[0]["metric"] != "ndci":
        return samples, []
    latest = timestamp(samples[0]["observed_at"])
    limit = settings["max_observation_age_hours"]
    if limit is not None and now - latest >= timedelta(hours=limit):
        age = samples[0]["age_hours"]
        return [], [f"Последний пригодный снимок устарел. Ему {age} ч, нужен снимок моложе {limit:g} ч.",
                    *rejected]
    if len(samples) == 1:
        issues = ["Для оценки изменения NDCI нужен второй пригодный снимок за другую дату."]
        if same_day:
            issues.append("Все пригодные снимки сделаны в один день по UTC.")
        return samples, issues + rejected
    gap = latest - timestamp(samples[1]["observed_at"])
    max_gap = settings["max_pair_gap_hours"]
    if samples[1]["metric"] != "ndci":
        return samples[:1], ["На втором снимке нет NDCI для сравнения."]
    if gap > timedelta(hours=max_gap):
        hours = round(gap.total_seconds() / 3600, 2)
        return samples[:1], [f"Между снимками {hours} ч. Для сравнения NDCI допустимо не более {max_gap:g} ч."]
    return samples, []
