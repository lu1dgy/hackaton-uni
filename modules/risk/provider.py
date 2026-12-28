"""English globe card for AlgaDoc. The engine owns all screening decisions."""
import re

from .engine import analyze, load_settings, ui_payload


# Translate the diagnostic delivered by the engine. Never rerun classification
# against a different age limit to infer why the original assessment failed.
_DIAGNOSTICS = {
    "Данные о воде не поступили.": "Water observations were unavailable. A forecast alone cannot assess this site.",
    "Не указано, когда": "The water retrieval time is missing.",
    "Данные о воде стали": "Water observations were unavailable at the assessment time.",
    "Снимок стал доступен": "The image was unavailable at the assessment time.",
    "Не указано время доступности": "The image retrieval time is missing.",
    "У снимка не указано": "The image capture time is missing.",
    "Время съёмки позже": "The image was captured after the assessment time.",
    "В наблюдении нет": "The sample has no NDCI measurement.",
    "Для NDCI нужна": "NDCI must be unitless.",
    "Значение NDCI": "The NDCI value is missing or outside the range −1 to 1.",
    "Число пригодных пикселей": "The usable pixel count is invalid.",
    "На втором снимке нет": "The second image has no NDCI value for comparison.",
    "Все пригодные снимки": "All qualifying images were captured on the same UTC day.",
}


def _diagnostics(reasons, water, cfg):
    if not water.get("observations"):
        if water.get("source_status") == "unavailable":
            return ["Earth Search is unavailable. The scene search could not be completed."]
        reason = {
            "no_scenes": "Earth Search found no scenes here in the last 45 days.",
            "filtered_out": "Scenes were found, but none passed the water and quality checks.",
            "read_errors": "The satellite images could not be read. Try again later.",
        }.get(water.get("empty_reason"))
        if reason:
            return [reason]
    if water.get("error") in ("search_failed", "read_failed"):
        return ["The satellite catalogue search failed." if water["error"] == "search_failed"
                else "The satellite images could not be read."]
    lines = []
    for note in reasons:
        numbers = re.findall(r"\d+(?:\.\d+)?", note)
        if note.startswith("Последний пригодный снимок устарел") and len(numbers) >= 2:
            lines.append(f"The latest usable image is too old ({numbers[0]} h).")
        elif note.startswith("Нет пригодного наблюдения"):
            detail = water.get("limitation", "")
            text = "The water source returned no usable observations"
            if "45 д" in detail or "45 days" in detail:
                text += " in the last 45 days"
            lines.append(text + ".")
            if "Some scenes could not be read" in detail:
                lines.append("Some satellite scenes could not be read.")
        elif note.startswith("Пригодных пикселей только") and len(numbers) >= 3:
            lines.append(f"Only {numbers[0]} of {numbers[1]} pixels qualified. At least {numbers[2]} are required.")
        elif note.startswith("Для расчёта нужен участок"):
            lines.append(f"The sample must contain {cfg['total_pixels']} pixels.")
        elif note.startswith("Между снимками") and len(numbers) >= 2:
            lines.append(f"The images are {numbers[0]} h apart. The maximum gap is {numbers[1]} h.")
        else:
            for prefix, text in _DIAGNOSTICS.items():
                if note.startswith(prefix):
                    lines.append(text)
                    break
    return list(dict.fromkeys(lines))


def _ndci_reasons(samples, evidence, cfg):
    current = samples[0]
    level = "at or above" if evidence["level_hit"] else "below"
    reasons = [
        f"NDCI was {current['value']:.5f} (unitless) on {current['observed_at'][:10]}, "
        f"{current['age_hours']:g} h ago. This is {level} the {cfg['ndci_level']:g} threshold."
    ]
    if len(samples) == 1:
        reasons.append("A second usable image from a different day is needed to assess change.")
    else:
        previous = samples[1]
        rise = "reached" if evidence["rise_hit"] else "not reached"
        reasons.append(
            f"NDCI changed by {evidence['delta_ndci']:+.5f} from {previous['value']:.5f} "
            f"on {previous['observed_at'][:10]}. The increase threshold of "
            f"+{cfg['ndci_increase']:g} was {rise}."
        )
    return reasons


def risk(request, weather, water):
    """Return the six risk fields plus the unmodified data quality assessment."""
    cfg = load_settings()
    original, details = analyze(request, weather, water, settings=cfg)
    payload = ui_payload(request, original, details)
    result = payload["risk"]
    samples = details["water"]
    forecast = details["weather"]
    limits = []
    if not samples:
        reasons = _diagnostics(result["reasons"], water or {}, cfg) or ["No usable NDCI sample is available."]
        limits.append(f"Each sample needs at least {cfg['min_valid_pixels']} of {cfg['total_pixels']} valid pixels.")
        if cfg["max_observation_age_hours"] is not None:
            limits.append(f"The latest image must be less than {cfg['max_observation_age_hours']:g} h old.")
    elif samples[0]["metric"] == "surface_change":
        reasons = ["The simulated observation recorded a surface change."
                   if samples[0]["value"] == "change_detected"
                   else "The simulated observation recorded no surface change."]
    else:
        reasons = _ndci_reasons(samples, details["evidence"], cfg)
        if len(samples) == 1:
            reasons = _diagnostics(result["reasons"], water or {}, cfg) + reasons
            limits.append("Only one image qualified for comparison.")
        limits.append("These provisional NDCI thresholds apply to the sampled area only.")

    if samples and water.get("source_status") == "degraded":
        limits.append("Some satellite scenes could not be read. Only usable samples were assessed.")
    if result["status"] == "unknown":
        result["valid_until"] = request["as_of"]
    if samples and samples[0]["age_hours"] > cfg["quality_fresh_hours"]:
        limits.append(f"The latest qualifying image is over {cfg['quality_fresh_hours']:g} h old.")
    if forecast["complete_hours"] < forecast["expected_hours"]:
        limits.append(f"Complete weather data cover {forecast['complete_hours']} of "
                      f"{forecast['expected_hours']} forecast hours.")
    if result["mode"] == "simulation":
        limits.append("Training simulation only.")
    else:
        limits.append("Weather is shown separately. This screening cannot confirm or rule out "
                      "a bloom or toxins.")
    summary = reasons[0]
    if samples and samples[0]["metric"] == "ndci":
        evidence = details["evidence"]
        if len(samples) == 1:
            summary = f"NDCI {samples[0]['value']:.5f}. Only one image qualified."
        else:
            summary = (f"NDCI {samples[1]['value']:.5f} → {samples[0]['value']:.5f} "
                       f"({evidence['delta_ndci']:+.5f}).")
        if result["status"] == "unknown":
            summary = (reasons[0] if len(reasons) > 2
                       else "Only one usable image. A second day is needed to assess the change in NDCI.")
        elif evidence["rise_hit"] and evidence["level_hit"]:
            summary += " Both thresholds were met."
        elif evidence["rise_hit"]:
            summary += " The increase reached the screening threshold."
        elif evidence["level_hit"]:
            summary += " The level reached the screening threshold."
    return {**result, "summary": summary, "reasons": reasons, "limitation": " ".join(limits),
            "data_quality": payload["data_quality"]}
