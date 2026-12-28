"""Полнота и свежесть входов. Результат не влияет на классификацию."""
from .schemas import FIELDS


def assess_quality(forecast, samples, water_issues, cfg, mode):
    total = forecast["expected_hours"]
    counts = forecast["present_by_field"]
    missing = {key: total - counts[key] for key in FIELDS if counts[key] < total}
    complete = forecast["complete_hours"]
    notes = [*water_issues, *forecast["issues"]]
    if missing:
        names = {"air_temp_c": "температура", "wind_m_s": "ветер",
                 "precip_mm": "осадки", "shortwave_w_m2": "солнечная радиация"}
        notes.append("Пропуски по часам — " + ", ".join(
            f"{names[k]} ({v})" for k, v in missing.items()) + ".")
    age = samples[0]["age_hours"] if samples else None
    fresh = cfg.get("quality_fresh_hours", 72)
    if age is not None and age > fresh:
        notes.append(f"Последнее наблюдение старше {fresh} ч.")
    if mode == "simulation":
        notes.append("Учебные данные.")
    if not samples or complete == 0:
        level = "low"
    elif len(samples) < 2 or complete < total or age > fresh or mode == "simulation":
        level = "medium"
    else:
        level = "high"
    return {
        "level": level,
        "weather_coverage": round(100 * complete / total, 2),
        "weather_field_coverage": {k: round(100 * counts[k] / total, 2) for k in FIELDS},
        "missing_fields": list(missing),
        "missing_hours": missing,
        "water_observations": len(samples),
        "latest_usable_age_hours": age,
        "limitations": notes,
    }
