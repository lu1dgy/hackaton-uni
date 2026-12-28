"""AlgaDoc · portable, offline view of completed Sentinel-2 history exports."""
import csv
import gzip
import hashlib
import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "history"
ATLAS = ROOT.parents[2] / "design/globe/assets/AlgaDoc-satellite-history.json"
FIELDS = ("reservoir_id", "site_id", "lat", "lon", "observed_at", "available_at",
          "scene_id", "ndci", "valid_pixels", "total_pixels", "area_m2", "source")
LOG_FIELDS = FIELDS + ("algorithm", "status", "reason", "scl_classes")
MONTH_FIELDS = ("month", "calendar_days", "checked_days", "usable_days", "candidates",
                "usable", "filtered", "read_error", "cloud", "land", "other", "insufficient_pixels")


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, fields, rows):
    tmp = path.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def write_json(path, data, *, compact=False):
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False,
                              **({"separators": (",", ":")} if compact else {"indent": 2}))
                   + "\n", encoding="utf-8")
    tmp.replace(path)


def dates(first, last):
    for i in range((last-first).days + 1):
        yield (first + timedelta(days=i)).isoformat()


def expand(ranges):
    return {d for r in ranges for d in dates(date.fromisoformat(r["start"]), date.fromisoformat(r["end"]))}


def intervals(days):
    ranges = []
    for d in sorted(days):
        if ranges and (date.fromisoformat(d) - date.fromisoformat(ranges[-1]["end"])).days == 1:
            ranges[-1]["end"] = d
        else:
            ranges.append({"start": d, "end": d})
    return ranges


def exclusion(row):
    if row["reason"] == "insufficient_pixels":
        return "insufficient_pixels"
    codes = set(row.get("scl_classes", "").split())
    if codes & {"4", "5"}:
        return "land"
    if codes & {"3", "8", "9", "10"}:
        return "cloud"
    return "other"


def monthly(start, end, checked, scenes, days):
    groups = {}
    for d in dates(start, end):
        group = groups.setdefault(d[:7], Counter())
        group["calendar_days"] += 1
        group["checked_days"] += int(d in checked)
    for r in scenes:
        group = groups[r["observed_at"][:7]]
        group["candidates"] += 1
        group[r["status"]] += 1
        if r["status"] == "filtered":
            group[exclusion(r)] += 1
    for r in days:
        groups[r["observed_at"][:7]]["usable_days"] += 1
    return [dict(month=m, **{k: g[k] for k in MONTH_FIELDS[1:]}) for m, g in groups.items()]


def locate(lat, lon):
    for path in ROOT.glob("*/AlgaDoc-manifest.json"):
        site = json.loads(path.read_bytes())["site"]
        if (site["lat"], site["lon"]) == (lat, lon):
            return path.parent


SUMMARY = ROOT / "AlgaDoc-summary.csv"
OPTICAL = ROOT.parents[1] / "outlook/data"


def survey_id(site):
    """A numeric reservoir name by itself does not establish a HydroLAKES ID."""
    if not SUMMARY.is_file():
        return None
    with SUMMARY.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row["site_id"] != site["site_id"]:
                continue
            if (row["reservoir_id"] != site["reservoir_id"] or row["open_water_confirmed"] != "yes"
                    or any(float(row[k]) != float(site[k]) for k in ("lat", "lon"))):
                raise ValueError("Station does not match the open-water survey")
            return int(row["reservoir_id"])
    return None


def lake_context(result):
    """Retrospective same-day comparison only. Never supply these rows to the forecast."""
    site = result["site"]
    lake_id = survey_id(site)
    if lake_id is not None:
        result["survey_csv"] = SUMMARY.read_text(encoding="utf-8-sig")
    else:
        depths = ATLAS.with_name("depths.json")
        if depths.is_file():
            lake_id = json.loads(depths.read_bytes()).get(site["reservoir_id"], {}).get("Hylak_id")
    source = OPTICAL / "AlgaDoc-optical-history.json.gz"
    audit = OPTICAL / "AlgaDoc-optical-audit.json"
    if not lake_id or not source.is_file() or not audit.is_file():
        return
    with gzip.open(source) as f:
        lake = json.load(f).get(str(lake_id))
    if not lake:
        return
    x1, y1, x2, y2 = lake["bounds"]
    if (lake["hydrolakes"] != lake_id or not x1 <= site["lon"] <= x2 or not y1 <= site["lat"] <= y2):
        raise ValueError("Point and optical history do not match")
    metadata = json.loads(audit.read_bytes())
    dates = {r["observed_at"][:10] for r in result["days"]}
    matches = {}
    for row in lake["days"]:
        stamp = row["date"]
        if (stamp not in dates or stamp > metadata["as_of"] or row["cells"] < 20
                or not 0.1 <= row["coverage"] <= 1 or not -1 <= row["ndci_median"] <= 1):
            continue
        matches[stamp] = {k: row[k] for k in ("ndci_median", "cells", "coverage", "scenes")}
    result["lake_context"] = dict(lake_id=lake_id, name=lake["name"], as_of=metadata["as_of"],
                                  source=metadata["source"], matches=matches)


def archive(path):
    """Build from the portable files only. Omit stale joins after changes."""
    manifest = json.loads((path / "AlgaDoc-manifest.json").read_bytes())
    result = {k: manifest[k] for k in ("site", "source", "algorithm", "start", "end",
                                      "checked_at", "coverage", "errors")}
    site = result["site"]
    rows = read_csv(path / "AlgaDoc-water.csv")
    scene_file = path / "AlgaDoc-scenes.csv"
    result["scenes"] = []
    for row in read_csv(scene_file):
        if any(row[k] != site[k] for k in ("site_id", "reservoir_id")) or any(
                float(row[k]) != site[k] for k in ("lat", "lon")):
            raise ValueError("Water sample belongs to another point")
        sample = {k: row[k] for k in LOG_FIELDS[4:]}
        for k in ("ndci", "valid_pixels", "total_pixels", "area_m2"):
            sample[k] = (float if k == "ndci" else int)(sample[k]) if sample[k] else None
        if sample["status"] == "filtered":
            sample["exclusion"] = exclusion(row)
        result["scenes"].append(sample)
    daily = {}
    for r in result["scenes"]:
        if r["status"] == "usable":
            daily[r["observed_at"][:10]] = {k: r[k] for k in FIELDS[4:]}
    result["days"] = list(daily.values())
    if len(daily) != len(rows) or any(
            any(row[k] != site[k] for k in ("site_id", "reservoir_id"))
            or any(float(row[k]) != site[k] for k in ("lat", "lon"))
            or any(row[k] != sample[k] for k in ("observed_at", "available_at", "scene_id", "source"))
            or any(float(row[k]) != sample[k] for k in ("ndci", "valid_pixels", "total_pixels", "area_m2"))
            for row, sample in zip(rows, result["days"])):
        raise ValueError("Daily samples disagree with the scene log")
    result["months"] = [{k: v if k == "month" else int(v) for k, v in row.items()}
                        for row in read_csv(path / "AlgaDoc-monthly.csv")]
    if (len(rows) != sum(r["usable_days"] for r in result["months"])
            or len(result["scenes"]) != sum(r["candidates"] for r in result["months"])):
        raise ValueError("Incomplete archive snapshot")
    weekly = path / "AlgaDoc-weekly-summary.json"
    if weekly.is_file():
        joined = json.loads(weekly.read_bytes())
        if (joined["site"] == site and joined.get("coverage") == result["coverage"]
                and joined.get("errors") == result["errors"]
                and joined.get("scenes_sha256") == hashlib.sha256(scene_file.read_bytes()).hexdigest()):
            joined["rows"] = [
                {"event": r["event"], "observed_at": r["observed_at"] or None,
                 "weather_complete": r["weather_complete"] == "1", "gap_reason": r["gap_reason"],
                 **{key: float(r[key]) if r[key] else None for key in ("ndci", "biomass_normalized", "age_hours")}}
                for r in read_csv(path / "AlgaDoc-weekly.csv")
                if result["start"] <= r["event"] <= result["end"]]
            joined["weather"] = {
                r["observed_at"]: {
                    "min_hours": min(int(v) for k, v in r.items() if k.endswith("_filled_hours")),
                    **{k: float(r[k]) if r[k] else None for k in
                       ("mean_air_temp_c", "mean_wind_m_s", "sum_precip_mm", "mean_shortwave_w_m2")}}
                for r in read_csv(path / "AlgaDoc-weekly-weather-at-scenes.csv") if r["window_hours"] == "168"}
            result["weekly"] = joined
    lake_context(result)
    return result


if __name__ == "__main__":
    folders = sorted(p.parent for p in ROOT.glob("*/AlgaDoc-manifest.json"))
    if not folders:
        raise SystemExit("No satellite archives to package")
    write_json(ATLAS, {"archives": [archive(p) for p in folders]}, compact=True)
    print(ATLAS, ATLAS.stat().st_size, "bytes")
