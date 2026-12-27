"""Independent, point-in-time evidence for the intake operator."""
import json
from pathlib import Path
from .validation import number, timestamp


def load_catalog():
    return json.loads(Path(__file__).with_name("species.json").read_text(encoding="utf8"))


def block(row, status, label, reason, limitation, action, **extra):
    return dict(status=status, label=label, reason=reason, source=row.get("source"),
                date=row.get("observed_at"), available_at=row.get("available_at"),
                limitation=limitation, action=action, **extra)


def species(rows, catalog):
    if not rows or not rows[0].get("original_name") or not rows[0].get("method"):
        return block(rows[0] if rows else {}, "unknown", "Species unidentified",
                     "Вид не определён", "Снимок и справочник не заменяют пробу.",
                     "Запросить идентификацию пробы.")
    row = rows[0]
    key = row.get("taxon_id")
    if catalog is None:
        catalog = load_catalog()
    ref = next((r for r in catalog if key and key in (
        r.get("taxon_id"), r.get("code"), r.get("legacy_id"))), None)
    depth = row.get("depth_m")
    place = row.get("location") or row["site_id"]
    reason = f"{row['original_name']} · {row['method']} · {place} · " + (
        f"{depth} м" if number(depth) else "глубина неизвестна")
    return block(row, "identified", "Species in sample", reason,
                 "Только для этой пробы. Размеры из атласа справочные.",
                 "Сверить с лабораторным анализом.", sample=row, reference=ref)


def freshness(row, now):
    try:
        return "current" if now < timestamp(row.get("valid_until")) else "expired"
    except ValueError:
        return "dated"


def toxins(rows, now):
    results = {}
    for row in rows:
        key = row.get("analyte"), row.get("fraction")
        if not all(key):
            continue
        period = freshness(row, now)
        slot = (*key, period)
        if slot in results:
            continue
        status = row.get("result")
        if status == "measured" and number(row.get("value")) and row.get("unit"):
            label, detail = "Measured", f"{row['value']} {row['unit']}"
        elif status == "below_lod":
            label, detail = "Below detection limit", "Ниже предела обнаружения"
        else:
            status, label, detail = "missing", "No result", "Нет результата"
        reason = " · ".join((*key, detail))
        results[slot] = block(row, status, label, reason,
                             "Результат относится к пробе. Вывода о безопасности нет.",
                             "Запросить актуальный анализ." if period != "current" or status == "missing"
                             else "Сверить результат с местным регламентом.",
                             validity=period, lab=row)
    if not results:
        return block({}, "missing", "No lab result", "Нет результатов анализа",
                     "Вид и NDCI не показывают концентрацию.", "Запросить анализ.", results=[])
    first = min(results.values(), key=lambda r: (r["validity"] != "current",
                                                r["status"] != "measured"))
    return dict(first, results=list(results.values()))


def pressure(row):
    if all(number(row.get(k)) for k in ("inlet", "outlet")) and row.get("unit"):
        return round(row["inlet"] - row["outlet"], 6)


def filter_load(rows, now):
    if not rows:
        return block({}, "unknown", "Load unknown", "Нагрузка неизвестна",
                     "Нет журнала выбранного узла.", "Запросить журнал фильтра.")
    row = rows[0]
    dp = pressure(row)
    flow = row.get("flow_m3h")
    baseline = next((r for r in rows[1:] if r.get("normal_shift") is True
                     and timestamp(r["observed_at"]) < timestamp(row["observed_at"])
                     and number(flow) and flow > 0 and r.get("flow_m3h") == flow
                     and r.get("unit") == row.get("unit") and pressure(r) is not None), None)
    volume, washes = row.get("volume_m3"), row.get("wash_causes")
    rate = None
    if number(volume) and volume > 0 and isinstance(washes, list):
        rate = round(washes.count("pressure") * 1000 / volume, 4)
    cause = ("Сигнал контроллера" if row.get("controller_alert") is True else
             "Правило оператора" if row.get("operator_inspect") is True else None)
    period = freshness(row, now)
    if cause and period == "current":
        status, label, action = "inspect", "Inspect filter", "Осмотреть фильтр по регламенту."
    elif cause:
        status, label, action = "dated_alert", "Past signal", "Уточнить текущий сигнал контроллера."
    elif dp is not None or rate is not None:
        status, label, action = "logged", "Filter log", "Сверить с регламентом узла."
    else:
        status, label, action = "unknown", "Load unknown", "Уточнить показания."
    normal = pressure(baseline) if baseline else None
    change = round(dp - normal, 6) if dp is not None and normal is not None else None
    return block(row, status, label, cause or ("Нагрузка неизвестна" if status == "unknown"
                 else "Показания журнала"), "Причина засора неизвестна.", action,
                 filter_id=row["filter_id"], validity=period, pressure_drop=dp,
                 unit=row.get("unit"), flow_m3h=flow, baseline=baseline,
                 normal_drop=normal, drop_change=change,
                 pressure_washes_per_1000m3=rate)


def operator_checks(request, site_id, samples, lab_results, filter_log, catalog):
    now = timestamp(request["as_of"])
    node = request.get("filter_id")

    def selected(rows):
        valid = []
        for r in rows or []:
            if not site_id or not request.get("reservoir_id") or (
                r.get("reservoir_id") != request["reservoir_id"] or r.get("site_id") != site_id
                or request.get("site_id", site_id) != site_id
            ):
                continue
            try:
                if timestamp(r.get("observed_at")) <= timestamp(r.get("available_at")) <= now:
                    valid.append(r)
            except ValueError:
                continue
        return sorted(valid, key=lambda r: (timestamp(r["observed_at"]),
                                            timestamp(r["available_at"])), reverse=True)

    logs = [r for r in selected(filter_log) if node and r.get("filter_id") == node]
    return dict(species=species(selected(samples), catalog),
                toxins=toxins(selected(lab_results), now), filter=filter_load(logs, now))
