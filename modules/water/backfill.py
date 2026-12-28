"""AlgaDoc · retrospective Sentinel-2 extraction. Independent of the live cache."""
import argparse
import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import rasterio

from . import water
from .history_export import (FIELDS, LOG_FIELDS, MONTH_FIELDS, dates, expand, intervals, monthly,
                             read_csv, write_csv, write_json)
from .stac_history import PC, PC_COLLECTION, acquisition, catalogue, for_sampling, planetary, stamp

PROVIDERS = {
    "c1": water.STAC + "/collections/" + water.COLLECTION,
    "planetary": PC + "/collections/" + PC_COLLECTION,
    "earth": water.STAC + "/collections/" + PC_COLLECTION,
}
INDEX = ("provider", "scene_id", "observed_at", "acquisition", "processing_baseline",
         "product_uri", "nodata_percent", "selected_scene_id")
DAY = timedelta(days=1)
SOURCE_ERRORS = (ValueError, TypeError, KeyError, IndexError, OSError, AttributeError, OverflowError)


def measure(site, scene):
    dt = water._utc_time(scene["properties"]["datetime"], "datetime")
    endpoint = PC if scene.get("_provider") == "planetary" else water.STAC
    row = {**site, "scene_id": scene["id"], "observed_at": stamp(dt),
           "algorithm": water.ALGORITHM_VERSION,
           "source": f"{endpoint}/collections/{scene['collection']}/items/{scene['id']}"}
    try:
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT="20",
                          GDAL_HTTP_CONNECTTIMEOUT="6", GDAL_HTTP_MAX_RETRY="1"):
            obs = water.sample(for_sampling(scene), site["lon"], site["lat"], diagnostics=row)
    except (rasterio.errors.RasterioError, KeyError, IndexError, ValueError, TypeError, OSError, AttributeError, OverflowError) as exc:
        row.update(status="read_error", reason=type(exc).__name__)
        return row
    if obs is None:
        row["status"] = "filtered"
    else:
        row.update(status="usable", available_at=water.utcnow(), ndci=obs["value"],
                   valid_pixels=obs["valid_pixels"], total_pixels=25, area_m2=obs["area_m2"])
    return row


def daily(rows):
    best = {}
    for row in rows:
        if row["status"] == "usable":
            dt = water._utc_time(row["observed_at"], "observed_at")
            key = (dt, row["scene_id"])
            if dt.date() not in best or key > best[dt.date()][0]:
                best[dt.date()] = key, row
    return [best[day][1] for day in sorted(best)]


def search(provider, site, lo, hi):
    if provider == "planetary":
        return planetary(site, lo, hi)
    if provider == "earth":
        return catalogue(site, lo, hi, PC_COLLECTION)
    return catalogue(site, lo, hi)


def scan(provider, site, start, end, now):
    lo = datetime.combine(start, time.min, UTC)
    hi = min(now, datetime.combine(end + DAY, time.min, UTC))
    items = {}
    for s in search(provider, site, lo, hi):
        t = water._utc_time(s["properties"]["datetime"], "datetime")
        if not lo <= t < hi or s["id"] in items:
            raise ValueError("Unexpected scene")
        row = {"provider": provider, "scene_id": s["id"], "observed_at": stamp(t),
               "acquisition": acquisition(s),
               "product_uri": s["properties"].get("s2:product_uri", ""),
               "nodata_percent": s["properties"].get("s2:nodata_pixel_percentage", ""),
               "processing_baseline": s["properties"].get("s2:processing_baseline", "")}
        items[s["id"]] = row, {**s, "_provider": provider}
    return items


def resolve(inventory, saved=None, fresh=None):
    # One processing per orbit and tile. Prefer C1, then MPC, then legacy
    # Earth Search. Stable ID order breaks ties within a provider.
    groups = defaultdict(list)
    for row in sorted(inventory.values(), key=lambda r: (
            -list(PROVIDERS).index(r["provider"]), r["scene_id"]), reverse=True):
        groups[row["acquisition"]].append(row)
    chosen = set()
    for group in groups.values():
        winner = group[0]["scene_id"]
        # Split granules can share an orbit and tile while only one covers the
        # point. Try another product only on nodata, never to evade a cloud,
        # land or low valid-pixel rejection. A mirror of the same SAFE adds nothing.
        tried = set()
        for row in group:
            sid = row["scene_id"]
            product = row.get("product_uri") or sid
            if product in tried or (sid != winner and row.get("nodata_percent") not in (None, "")
                                    and float(row["nodata_percent"]) == 100):
                continue
            tried.add(product)
            record = (saved or {}).get(sid)
            if record is None and fresh is not None and sid not in fresh:
                continue
            if record and (record.get("reason") in {"masked_pixels", "incomplete_window"}
                           or record.get("scl_classes") == "0"):
                continue
            winner = sid
            break
        chosen.add(winner)
        for row in group:
            row["selected_scene_id"] = winner
    return chosen


def collect(site, first, last, now, providers, old, inventory):
    previous = old.get("provider_coverage", {})
    covered = {p: expand(previous.get(p, [])) for p in providers}
    # A search on the current UTC day only ran up to checked_at. Do not
    # promote that day to a completed historical day as time advances.
    if old:
        edge = water._utc_time(old["checked_at"], "checked_at").date()
        if edge < now.date() and any(str(edge) in days for days in covered.values()):
            for days in covered.values():
                days.discard(str(edge))
            if first == edge + DAY:
                first = edge
    errors = {}
    for error in old.get("errors", []):
        for d in expand([error]):
            errors[error["provider"], d] = error["reason"]
    fresh = {}
    # Limit in-flight catalogues. Never declare a whole season empty on an
    # unavailable, truncated or inconsistent response.
    with ThreadPoolExecutor(max_workers=3) as pool:
        for year in range(first.year, last.year+1):
            start, end = max(first, date(year, 1, 1)), min(last, date(year, 12, 31))
            days = set(dates(start, end))
            jobs = {p: pool.submit(scan, p, site, start, end, now) for p in providers}
            for p, job in jobs.items():
                try:
                    items = job.result()
                    previous_ids = {sid for sid, row in inventory.items()
                                    if row["provider"] == p and row["observed_at"][:10] in days}
                    if previous_ids - items.keys():
                        raise ValueError("Catalogue lost recorded scenes")
                    for sid, (idx, _) in items.items():
                        if sid in inventory and any(inventory[sid][k] != idx[k]
                                for k in ("provider", "acquisition", "observed_at")):
                            raise ValueError("Inconsistent metadata for a saved scene")
                except SOURCE_ERRORS as exc:
                    for d in days:
                        errors[p, d] = p + " · " + type(exc).__name__
                    print(start, end, p, type(exc).__name__, flush=True)
                    continue
                for d in days:
                    errors.pop((p, d), None)
                covered[p].update(days)
                for sid, (idx, s) in items.items():
                    inventory[sid], fresh[sid] = idx, s
                print(start, end, p, len(items), flush=True)
    failures = []
    for p, reason in sorted(set((p, reason) for (p, d), reason in errors.items())):
        failed = {d for (name, d), why in errors.items() if name == p and why == reason}
        failures.extend(dict(span, provider=p, reason=reason) for span in intervals(failed))
    return fresh, covered, failures


def validate(row, site):
    if (row["reservoir_id"] != site["reservoir_id"] or row["site_id"] != site["site_id"]
            or float(row["lat"]) != site["lat"] or float(row["lon"]) != site["lon"]
            or row["algorithm"] != water.ALGORITHM_VERSION):
        raise ValueError("Use a separate directory per site and algorithm")
    if row["status"] == "usable":
        if (water._utc_time(row["available_at"], "available_at") <
                water._utc_time(row["observed_at"], "observed_at")
                or not -1 <= float(row["ndci"]) <= 1 or not 20 <= int(row["valid_pixels"]) <= 25):
            raise ValueError("Invalid saved sample")
    elif row["status"] not in {"filtered", "read_error"}:
        raise ValueError("Invalid saved status")


def recover(out, site):
    saved = {}
    for name in ("AlgaDoc-scenes.csv", "AlgaDoc-superseded.csv"):
        path = out / name
        for row in read_csv(path) if path.exists() else []:
            validate(row, site)
            saved[row["scene_id"]] = row
    # Append each result as soon as it finishes, including its first receipt.
    journal = out / ".AlgaDoc-pending.jsonl"
    if journal.is_file():
        with journal.open("rb+") as f:
            while line := f.readline():
                if not line.endswith(b"\n"):
                    f.truncate(f.tell()-len(line))  # torn last write after interruption
                    break
                row = json.loads(line)
                validate(row, site)
                saved[row["scene_id"]] = row
    return journal, saved


def sample_pending(site, missing, workers, journal, saved, progress):
    def report(done):
        if progress:
            write_json(progress, {"done": done, "total": len(missing)})
    report(0)
    with ThreadPoolExecutor(max_workers=workers) as pool, journal.open("a", encoding="utf-8") as f:
        jobs = [pool.submit(measure, site, s) for s in missing]
        for done, job in enumerate(as_completed(jobs), 1):
            row = job.result()
            validate(row, site)
            print(json.dumps(row, allow_nan=False), file=f, flush=True)
            saved[row["scene_id"]] = row
            report(done)
            if done % 25 == 0:
                print(done, "/", len(missing), flush=True)


@contextmanager
def exclusive(out):
    # The atlas server and CLI run on macOS/Linux. Lock the directory itself
    # so that replacing an individual CSV never drops the lock.
    import fcntl
    fd = os.open(out, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def extract(site, first, last, out, workers=6, *, progress=None, c1_only=None):
    now = datetime.now(UTC)
    if isinstance(first, int):
        first = date(first, 1, 1)
    if isinstance(last, int):
        last = min(date(last, 12, 31), now.date())
    if not (1 <= workers <= 16 and -90 <= site["lat"] <= 90 and -180 <= site["lon"] <= 180
            and date(2015, 1, 1) <= first <= last <= now.date()
            and all(re.fullmatch(r"[\w][\w.@,+-]{0,199}", site[k]) for k in ("site_id", "reservoir_id"))):
        raise ValueError("Invalid coordinates, IDs, workers or date range")
    site = {key: site[key] for key in FIELDS[:4]}
    out.mkdir(parents=True, exist_ok=True)
    with exclusive(out):
        return _extract(site, first, last, out, workers, progress, c1_only, now)


def _extract(site, first, last, out, workers, progress, c1_only, now):
    manifest = out / "AlgaDoc-manifest.json"
    index = out / "AlgaDoc-catalogue.csv"
    old = json.loads(manifest.read_bytes()) if manifest.exists() else {}
    providers = old.get("providers", ["c1"] if c1_only else list(PROVIDERS))
    if old and (old["site"] != site or old["algorithm"] != water.ALGORITHM_VERSION
                or c1_only and providers != ["c1"]):
        raise ValueError("Use a separate directory per site, provider set and algorithm")
    journal, saved = recover(out, site)
    inventory = {row["scene_id"]: row for row in read_csv(index)} if index.exists() else {}
    fresh, covered, failures = collect(site, first, last, now, providers, old, inventory)
    attempted = set()
    while True:
        selected = resolve(inventory, saved, fresh)
        missing = [s for sid, s in fresh.items() if sid in selected and sid not in attempted and
                   (sid not in saved or saved[sid]["status"] == "read_error")]
        if not attempted or missing:
            print(len(missing), "to sample", flush=True)
        if not missing:
            break
        sample_pending(site, missing, workers, journal, saved, progress)
        attempted.update(s["id"] for s in missing)
    # An initial import may contain pre-existing measurements from before
    # there was a catalogue sidecar. Never drop them if a query failed.
    selected.update(saved.keys() - inventory.keys())
    if selected - saved.keys():
        raise ValueError("Incomplete saved scene log. Retry the full requested period.")
    sort_key = lambda r: (water._utc_time(r["observed_at"], "observed_at"), r["scene_id"])
    rows = sorted((saved[sid] for sid in selected), key=sort_key)
    days = daily(rows)
    start = min(first, date.fromisoformat(old["start"]) if old else first)
    end = max(last, date.fromisoformat(old["end"]) if old else last)
    if rows:
        start = min(start, date.fromisoformat(rows[0]["observed_at"][:10]))
        end = max(end, date.fromisoformat(rows[-1]["observed_at"][:10]))
    checked = set.intersection(*covered.values()) - expand(failures)
    months = monthly(start, end, checked, rows, days)
    summary = {
        "site": site, "start": str(start), "end": str(end), "checked_at": stamp(now),
        "algorithm": water.ALGORITHM_VERSION, "mode": "retrospective",
        "source": water.SOURCE + (" · Microsoft Planetary Computer · Earth Search L2A" if len(providers)>1 else ""),
        "providers": providers, "collections": {p: PROVIDERS[p] for p in providers},
        "provider_coverage": {p: intervals(c) for p, c in covered.items()},
        "catalogue_items": dict(Counter(r["provider"] for r in inventory.values())),
        "coverage": intervals(checked), "errors": failures,
        "totals": {k: sum(m[k] for m in months) for k in MONTH_FIELDS[1:]},
        "first_observed_at": days[0]["observed_at"] if days else None,
        "last_observed_at": days[-1]["observed_at"] if days else None,
    }
    retired = [row for sid, row in saved.items() if sid not in selected]
    if retired:
        write_csv(out / "AlgaDoc-superseded.csv", LOG_FIELDS, sorted(retired, key=sort_key))
    else:
        (out / "AlgaDoc-superseded.csv").unlink(missing_ok=True)
    write_csv(index, INDEX, sorted(inventory.values(), key=sort_key))
    write_csv(out / "AlgaDoc-scenes.csv", LOG_FIELDS, rows)
    write_csv(out / "AlgaDoc-water.csv", FIELDS, days)
    write_csv(out / "AlgaDoc-monthly.csv", MONTH_FIELDS, months)
    write_json(manifest, summary)
    journal.unlink(missing_ok=True)
    # Only sites already carrying a local IOLR join opt in to rebuilding it.
    # On other points the satellite pipeline has no weather dependencies.
    weekly = out / "AlgaDoc-weekly-summary.json"
    if weekly.exists() and site["site_id"] == "kinneret-tal-a":
        previous = json.loads(weekly.read_bytes())
        if (previous.get("coverage") != summary["coverage"] or previous.get("errors") != failures
                or previous.get("scenes_sha256") != hashlib.sha256((out / "AlgaDoc-scenes.csv").read_bytes()).hexdigest()):
            from .match_history import build
            build(out)
    print(summary["totals"])
    return not (any(e["start"] <= str(last) and e["end"] >= str(first) for e in failures)
                or any(r["status"] == "read_error" and str(first) <= r["observed_at"][:10] <= str(last)
                       for r in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, nargs="?", help="JSON with site and inclusive start, end")
    parser.add_argument("out", type=Path)
    parser.add_argument("--lat", type=float)
    parser.add_argument("--lon", type=float)
    parser.add_argument("--site-id")
    parser.add_argument("--reservoir-id")
    parser.add_argument("--start", help="First UTC date, YYYY-MM-DD")
    parser.add_argument("--end", help="Last UTC date, YYYY-MM-DD")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--progress", type=Path)
    parser.add_argument("--c1-only", action="store_true", default=None, help="Reproduce the Earth Search C1 control")
    args = parser.parse_args()
    try:
        if args.manifest:
            if any(getattr(args, k) is not None for k in (*FIELDS[:4], "start", "end")):
                parser.error("Provide either a manifest or explicit site and dates")
            settings = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
            site, start, end = settings["site"], settings["start"], settings["end"]
            if settings.get("providers") == ["c1"]:
                args.c1_only = True
        else:
            if any(getattr(args, k) is None for k in ("lat", "lon", "start", "end")):
                parser.error("Specify --lat --lon --start --end or a manifest")
            key = args.site_id or f"point@{args.lat},{args.lon}"
            site = dict(lat=args.lat, lon=args.lon, site_id=key, reservoir_id=args.reservoir_id or key)
            start, end = args.start, args.end
        ok = extract(site, date.fromisoformat(start), date.fromisoformat(end), args.out, args.workers,
                     progress=args.progress, c1_only=args.c1_only)
    except SOURCE_ERRORS as exc:
        parser.error(str(exc))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
