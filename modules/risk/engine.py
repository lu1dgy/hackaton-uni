import json
from pathlib import Path
from .schemas import Risk
from .validation import validate_request, weather_summary, water_summary
from .explanations import DEMO
from .model import classify, validity
from .quality import assess_quality


def load_settings():
    return json.loads(Path(__file__).with_name("config.json").read_text(encoding="utf-8-sig"))


def analyze(request, weather, water, *, archive=False, settings=None):
    cfg = load_settings() if settings is None else settings
    now, end = validate_request(request)
    weather, water = weather or {}, water or {}
    modes = {block["mode"] for block in (weather, water) if block}
    if not modes <= {"simulation", "live", "archive"}:
        raise ValueError("Неизвестный mode")
    mode = "archive" if archive or "archive" in modes or not modes else "live"
    if "simulation" in modes:
        mode = "simulation"
    forecast = weather_summary(weather, now, end, cfg)
    samples, issues = water_summary(water, now, cfg)
    limits = issues + forecast["issues"]
    status = "unknown"
    expiry = now
    reasons = issues
    evidence = {}
    if samples:
        latest = samples[0]
        if mode == "simulation" and latest["metric"] == "surface_change":
            status, reason = DEMO[latest["value"]]
            reasons = [reason]
            expiry = end
        else:
            status, reasons, evidence = classify(samples, cfg)
            if status == "unknown":
                reasons = issues + reasons
            else:
                expiry = validity(samples, cfg, end)
            limits.append("Пробные пороги NDCI для одного участка. Погода показана отдельно.")
    if mode == "simulation":
        limits.append("Учебная симуляция.")
    else:
        limits.append("Статус не подтверждает и не исключает цветение или токсины.")
    risk: Risk = {
        "mode": mode, "status": status,
        "valid_until": expiry.isoformat().replace("+00:00", "Z"),
        "reasons": reasons, "limitation": " ".join(limits),
        "action_id": cfg["actions"][status],
    }
    signal = None if status == "unknown" else status in ("watch", "priority")
    quality = assess_quality(forecast, samples, issues, cfg, mode)
    return risk, {"data_quality": quality, "weather": forecast, "water": samples, "review_needed": signal,
                  "evidence": evidence, "model": "demo" if mode == "simulation" else "ndci-screen-v1"}


def ui_payload(request, risk, diagnostics):
    """Привязка результата и качества одного расчёта к исходному запросу."""
    return {"request": dict(request), "risk": risk, "data_quality": diagnostics["data_quality"]}


def assessment(request, weather, water, *, archive=False, settings=None):
    result, diagnostics = analyze(request, weather, water, archive=archive, settings=settings)
    return ui_payload(request, result, diagnostics)


def calculate_risk(request, weather, water, *, archive=False, settings=None) -> Risk:
    """Публичная функция для backend. Возвращает только шесть полей risk."""
    return analyze(request, weather, water, archive=archive, settings=settings)[0]
