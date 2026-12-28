"""AlgaDoc · offline coverage of Station A, the IOLR series and ERA5.

Run from the project root with python3 -m modules.water.match_history.
This is a retrospective, site-specific export. It never writes to the live cache.
"""
import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from modules.weather.history import core as weather
from modules.weather.history.core import SITE, HOUR, parse, stamp


HERE = Path(__file__).resolve().parent
WEATHER = HERE.parent / "weather" / "history"
ARCHIVE = HERE / "history" / SITE["site_id"]
WEEK = 168
DAY = timedelta(days=1)
SCENE_KEYS = ("observed_at", "available_at", "scene_id", "ndci", "valid_pixels",
              "total_pixels", "area_m2", "source")
WEATHER_KEYS = ("quality", "direction_quality", "wind_vector_hours",
                *(f + "_filled_hours" for f in weather.METRICS), *weather.METRICS.values())


def read_rows(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def check_site(row):
    if (row["site_id"] != SITE["site_id"] or row["reservoir_id"] != SITE["reservoir_id"]
            or float(row["lat"]) != SITE["lat"] or float(row["lon"]) != SITE["lon"]):
        raise ValueError("The IOLR comparison is restricted to Station A")


def scene_order(row):
    return parse(row["observed_at"]), row["scene_id"]


def dates(ranges):
    result = set()
    for item in ranges:
        first, last = date.fromisoformat(item["start"]), date.fromisoformat(item["end"])
        if last < first:
            raise ValueError("Reversed coverage range")
        result.update(first + i * DAY for i in range((last - first).days + 1))
    return result


def read_satellite(root):
    manifest = json.loads((root / "AlgaDoc-manifest.json").read_text(encoding="utf-8"))
    check_site(manifest["site"])
    covered, errors = dates(manifest["coverage"]), dates(manifest["errors"])
    if manifest.get("checked_at"):
        # Weekly cutoffs are at midnight. Today's partial coverage cannot certify
        # a window ending on the following midnight.
        checked = parse(manifest["checked_at"]).date()
        covered = {d for d in covered if d < checked}
    by_day = defaultdict(list)
    seen = set()
    for row in read_rows(root / "AlgaDoc-scenes.csv"):
        check_site(row)
        if not row["scene_id"] or row["scene_id"] in seen:
            raise ValueError("Missing or duplicate scene ID")
        seen.add(row["scene_id"])
        dt = parse(row["observed_at"])
        if row["status"] == "usable":
            if parse(row["available_at"]) < dt or not math.isfinite(float(row["ndci"])):
                raise ValueError("Invalid observation")
        elif row["status"] not in ("read_error", "filtered"):
            raise ValueError("Unknown scene status")
        by_day[dt.date()].append(row)
    for scenes in by_day.values():
        scenes.sort(key=scene_order)
    # Check the daily publication against the complete log. An as-of replay
    # may need an earlier scene from the same UTC day, so retain both.
    daily = list(read_rows(root / "AlgaDoc-water.csv"))
    expected = []
    for day in sorted(by_day):
        usable = [r for r in by_day[day] if r["status"] == "usable"]
        if usable:
            expected.append(usable[-1])
    if len(daily) != len(expected):
        raise ValueError("Daily CSV and scene log have different coverage")
    for row, scene in zip(daily, expected):
        check_site(row)
        if any(row[k] != scene[k] for k in SCENE_KEYS):
            raise ValueError("Daily CSV and scene log disagree")
    return by_day, covered, errors, daily


def satellite_window(cutoff, by_day, covered, errors):
    """Midnight UTC, inclusive lower bound and exclusive upper bound."""
    if cutoff != weather.midnight(cutoff.date()):
        raise ValueError("Expected a midnight UTC cutoff")
    days = [cutoff.date() - n * DAY for n in range(7, 0, -1)]
    candidates = [r for d in days for r in by_day.get(d, ())]
    usable = [r for r in candidates if r["status"] == "usable"]
    known = [r for r in usable if parse(r["available_at"]) < cutoff]
    filtered = [r for r in candidates if r["status"] == "filtered"]
    failures = [r for r in candidates if r["status"] == "read_error"]
    checked = len(covered.intersection(days) - errors)
    status = ("catalogue_error" if errors.intersection(days) else
              "outside_archive" if not checked else "partial_window" if checked < 7 else "complete")
    reason = ""
    if not usable:
        reason = (status if status != "complete" else "read_error" if failures else
                  "filtered" if filtered else "no_scene")
    # A failed later acquisition can change which scene is the latest.
    # Keep the measured value and expose uncertainty separately from a gap.
    latest_status = reason or status
    if usable and status == "complete" and failures and scene_order(failures[-1]) > scene_order(usable[-1]):
        latest_status = "later_read_error"
    result = {
        "catalogue_status": status, "checked_days": checked, "candidates": len(candidates),
        "filtered": len(filtered), "read_errors": len(failures),
        "read_error_days": len({parse(r["observed_at"]).date() for r in failures}),
        "latest_status": latest_status,
        "filter_reasons": "|".join(sorted({r["reason"] for r in filtered})),
        "scl_classes": " ".join(sorted({c for r in filtered for c in r["scl_classes"].split()})),
        "gap_reason": reason,
        "as_of_gap_reason": "" if known else "no_observation_received_before_cutoff",
    }
    for records, prefix in ((usable, ""), (known, "as_of_")):
        best = records[-1] if records else {}
        result.update({prefix + k: best.get(k) for k in SCENE_KEYS})
        result[prefix + "age_hours"] = (
            round((cutoff - parse(best["observed_at"])) / HOUR, 9) if best else None)
    return result


def load_windows(path, manifest_path):
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    check_site(manifest["site"])
    if manifest["source_type"] != "reanalysis":
        raise ValueError("Expected ERA5 reanalysis")
    windows = {}
    for r in read_rows(path):
        if int(r["window_hours"]) != WEEK:
            continue
        day = r["event"]
        cutoff = weather.midnight(date.fromisoformat(day))
        start = cutoff - WEEK * HOUR
        if (r["site_id"] != SITE["site_id"] or r["event_source"] != "IOLR"
                or parse(r["cutoff_utc"]) != cutoff or parse(r["window_start_utc"]) != start
                or day in windows):
            raise ValueError(f"Invalid ERA5 window for {day}")
        sources = [s for s in manifest["requests"] if s["start"] < day and s["end"] >= str(start.date())]
        cells = {(s["cell_lat"], s["cell_lon"]) for s in sources}
        if len(cells) != 1:
            raise ValueError(f"Missing or inconsistent ERA5 cell for {day}")
        cell_lat, cell_lon = cells.pop()
        windows[day] = {
            **{k: r[k] for k in WEATHER_KEYS},
            "biomass_normalized": float(r["biomass_normalized"]) if r["biomass_normalized"] else None,
            "weather_retrieved_at": stamp(max(parse(s["retrieved_at"]) for s in sources)),
            "cell_lat": cell_lat, "cell_lon": cell_lon, "weather_series": path.parent.name,
        }
    return windows


def weather_complete(row):
    return (row["quality"] == "complete" and
            all(int(row[f + "_filled_hours"]) == int(row["window_hours"]) for f in weather.METRICS))


def match_weeks(events, windows, by_day, covered, errors):
    rows = []
    for e in events:
        day, cutoff = e["event"], e["cutoff"]
        data = windows.get(day)
        if data is None:
            data = dict.fromkeys((*WEATHER_KEYS, "weather_retrieved_at", "cell_lat", "cell_lon", "weather_series"))
            data["quality"] = "missing"
        elif data["biomass_normalized"] != e["biomass_normalized"]:
            raise ValueError(f"IOLR value mismatch for {day}")
        row = {
            **SITE, "event": day, "event_source": e["event_source"], "cutoff_utc": stamp(cutoff),
            "window_start_utc": stamp(cutoff - WEEK * HOUR), "window_hours": WEEK,
            "biomass_normalized": e["biomass_normalized"],
            **satellite_window(cutoff, by_day, covered, errors),
            "weather_source": "Open-Meteo ERA5 reanalysis", **data,
        }
        row["weather_complete"] = int(weather_complete(row))
        row["weather_received_before_cutoff"] = int(bool(
            row["weather_complete"] and row["weather_retrieved_at"]
            and parse(row["weather_retrieved_at"]) < cutoff))
        row["matched"] = int(e["biomass_normalized"] is not None and bool(row["scene_id"])
                             and row["weather_complete"])
        # A missing prerequisite rules a historical match out. If all else is
        # present, IOLR still carries no time of laboratory result availability.
        row["matched_as_of"] = (None if row["as_of_scene_id"] and row["weather_received_before_cutoff"]
                                and e["biomass_normalized"] is not None else 0)
        rows.append(row)
    return rows


def summarize(rows):
    biomass = [r for r in rows if r["biomass_normalized"] is not None]
    return {
        "start": rows[0]["event"], "end": rows[-1]["event"], "iolr_dates": len(rows),
        "biomass_dates": len(biomass),
        "zero_biomass_dates": sum(r["biomass_normalized"] == 0 for r in biomass),
        "weather_complete": sum(r["weather_complete"] for r in rows),
        "satellite_dates": sum(bool(r["scene_id"]) for r in rows),
        "uncertain_latest": Counter(r["latest_status"] for r in rows
                                    if r["scene_id"] and r["latest_status"] != "complete"),
        "biomass_with_satellite": sum(bool(r["scene_id"]) for r in biomass),
        "matched_dates": sum(r["matched"] for r in rows),
        "matched_verified_dates": sum(r["matched"] for r in rows if r["latest_status"] == "complete"),
        "satellite_as_of_dates": sum(bool(r["as_of_scene_id"]) for r in rows),
        "weather_as_of_dates": sum(r["weather_received_before_cutoff"] for r in rows),
        "matched_as_of_dates": sum(r["matched_as_of"] == 1 for r in rows),
        "unknown_as_of_dates": sum(r["matched_as_of"] is None for r in rows),
        "gaps": Counter(r["gap_reason"] for r in rows if r["gap_reason"]),
        "biomass_gaps": Counter(r["gap_reason"] for r in biomass if r["gap_reason"]),
    }


def scene_weather(daily, weather_file):
    """Stream ERA5. Only the most recent 168 completed hourly positions are needed."""
    if not daily:
        return
    records = iter(read_rows(weather_file))
    row = next(records, None)
    previous = None
    index = {}
    for scene in daily:
        cutoff = parse(scene["observed_at"]).replace(minute=0, second=0, microsecond=0)
        start = cutoff - WEEK * HOUR
        index = {t: r for t, r in index.items() if t >= start}
        while row and (t := parse(row["time_utc"])) < cutoff:
            if (previous and previous >= t) or t != t.replace(minute=0, second=0, microsecond=0):
                raise ValueError("Non-hourly or unordered weather series")
            previous = t
            if t >= start:
                check_site(row)
                if row["model"] != weather.MODEL:
                    raise ValueError("Expected ERA5 reanalysis")
                for field in weather.METRICS:
                    row[field] = float(row[field]) if row[field] else None
                index[t] = row
            row = next(records, None)
        event = {"event": scene["observed_at"], "cutoff": cutoff, "event_source": "Sentinel-2"}
        for hours in weather.WINDOWS:
            w = weather.window(index, event, hours)
            del w["biomass_normalized"]
            sources = [r for t, r in index.items() if t >= cutoff - hours * HOUR]
            cells = {(r["cell_lat"], r["cell_lon"]) for r in sources}
            if len(cells) > 1:
                raise ValueError("Mixed ERA5 cells in a single window")
            cell_lat, cell_lon = cells.pop() if cells else (None, None)
            retrieved_at = max((parse(r["retrieved_at"]) for r in sources), default=None)
            gap = ("" if weather_complete(w) else "no_weather" if not sources else
                   "missing_hours" if len(sources) < hours else "incomplete_fields")
            yield {
                **SITE, **{k: scene[k] for k in SCENE_KEYS}, **w, "cell_lat": cell_lat, "cell_lon": cell_lon,
                "weather_source": "Open-Meteo ERA5 reanalysis",
                "weather_retrieved_at": stamp(retrieved_at) if retrieved_at else None,
                "weather_gap": gap,
            }


def scene_summary(rows, hours):
    selected = [r for r in rows if r["window_hours"] == hours]
    complete = [r for r in selected if not r["weather_gap"]]
    return {
        "window_hours": hours, "satellite_dates": len(selected), "weather_complete": len(complete),
        "start": complete[0]["observed_at"] if complete else None,
        "end": complete[-1]["observed_at"] if complete else None,
        "gaps": Counter(r["weather_gap"] for r in selected if r["weather_gap"]),
    }


def build(root=ARCHIVE):
    manifest = json.loads((root / "AlgaDoc-manifest.json").read_bytes())
    scene_hash = hashlib.sha256((root / "AlgaDoc-scenes.csv").read_bytes()).hexdigest()
    by_day, covered, errors, daily = read_satellite(root)
    events = weather.read_iolr(WEATHER / "dataset_ecolevol.csv", start=date(2000, 1, 1))
    data = WEATHER / "data"
    extended = data / "extended"
    pilot = data / "2018-2020"
    windows = load_windows(data / "extended-all/AlgaDoc-weather-windows.csv.gz",
                           extended / "AlgaDoc-weather-manifest.json")
    stage = load_windows(pilot / "AlgaDoc-weather-windows.csv", pilot / "AlgaDoc-weather-manifest.json")
    for day, w in stage.items():
        if day in windows and any(w[k] != windows[day][k] for k in (*WEATHER_KEYS, "biomass_normalized")):
            raise ValueError(f"Weather archives disagree for {day}")
    rows = match_weeks(events, windows, by_day, covered, errors)
    subset = match_weeks([e for e in events if e["cutoff"].year >= 2018], stage, by_day, covered, errors)
    at_scenes = list(scene_weather(daily, extended / "AlgaDoc-weather.csv.gz"))
    years = defaultdict(list)
    for r in rows:
        years[r["event"][:4]].append(r)
    overlap = []
    if by_day:
        start = weather.midnight(min(by_day))
        end = weather.midnight(max(by_day)) + DAY
        overlap = [r for r in rows if parse(r["cutoff_utc"]) > start and parse(r["window_start_utc"]) < end
                   and r["catalogue_status"] == "complete" and r["weather_complete"]]
    providers = sorted({urlsplit(r["source"]).hostname for scenes in by_day.values() for r in scenes
                        if urlsplit(r["source"]).hostname})
    summary = {
        "site": SITE, "window_hours": WEEK, "scenes_sha256": scene_hash,
        "coverage": manifest["coverage"], "errors": manifest["errors"],
        "all": summarize(rows), "pilot": summarize(subset),
        "overlap": summarize(overlap) if overlap else None,
        "satellite_providers": providers,
        "by_year": {year: summarize(values) for year, values in years.items()},
        "weather_at_scenes": scene_summary(at_scenes, WEEK),
        "weather_by_window": {str(h): scene_summary(at_scenes, h) for h in weather.WINDOWS},
        "method": [
            "IOLR dates use 00:00 UTC. The exact sampling hour is unknown.",
            "Latest usable observation in [cutoff - 168 h, cutoff). As-of also requires receipt before cutoff.",
            "Overlap counts complete catalogue and weather windows intersecting the first to last candidate day.",
            "matched_dates counts rows with biomass including zero, a usable scene and full ERA5 coverage.",
            "matched_verified_dates also requires complete catalogue coverage and no later unread scene.",
            "matched_as_of_dates counts confirmed historical matches only. IOLR result availability is unknown.",
            "ERA5 is reanalysis. Scene weather windows end at the start of the acquisition hour, exclusive.",
            "NDCI cannot establish bloom or toxicity. IOLR biomass is normalized for Microcystis flos-aquae.",
        ],
        "sources": [
            "Copernicus Sentinel-2 L2A, individual links in the scene rows",
            "ECMWF ERA5 via Open-Meteo (CC BY 4.0) https://open-meteo.com/en/docs/historical-weather-api",
            "Tal, Ostrovsky & Gal, Kinneret Limnological Laboratory, IOLR (2024) https://doi.org/10.5281/zenodo.11207098",
        ],
        "license": "AlgaDoc adaptation CC BY-SA 4.0 https://creativecommons.org/licenses/by-sa/4.0/",
    }
    if hashlib.sha256((root / "AlgaDoc-scenes.csv").read_bytes()).hexdigest() != scene_hash:
        raise ValueError("Scene log changed during the comparison. Re-run after backfill.")
    weather.write_csv(root / "AlgaDoc-weekly.csv", rows, list(rows[0]))
    weather.write_csv(root / "AlgaDoc-weekly-2018-2020.csv", subset, list(subset[0]))
    scene_columns = (*SITE, *SCENE_KEYS, "event", "event_source", "cutoff_utc", "window_start_utc",
                     "window_hours", *WEATHER_KEYS, "cell_lat", "cell_lon", "weather_source",
                     "weather_retrieved_at", "weather_gap")
    weather.write_csv(root / "AlgaDoc-weekly-weather-at-scenes.csv", at_scenes, scene_columns)
    weather.atomic(root / "AlgaDoc-weekly-summary.json",
                   (json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode())
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    report = build(parser.parse_args().archive)
    print(json.dumps({k: report[k] for k in ("all", "pilot", "weather_at_scenes")}, indent=2))
