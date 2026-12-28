"""Reconcile the two original AlgaDoc control CSVs with the independent C1 run."""
from datetime import date
from pathlib import Path

from .backfill import extract, validate
from .history_export import FIELDS, LOG_FIELDS, read_csv, write_csv

CONTROL = Path(__file__).resolve().parent / "history/kinneret-control"
SITE = dict(reservoir_id="kinneret", site_id="kinneret-control", lat=32.82, lon=35.59)


def original_rows(folder):
    by_id = {}
    for file in sorted((folder / "2026-12-27").glob("AlgaDoc-*-ndci.csv")):
        for row in read_csv(file):
            if row["scene_id"] in by_id:
                raise ValueError("Duplicate scene in control data")
            by_id[row["scene_id"]] = row
    verified = read_csv(folder / "AlgaDoc-verification.csv")
    for row in verified:
        validate(row, SITE)
        if row["status"] != "usable":
            continue
        original = by_id.pop(row["scene_id"])
        for key in FIELDS:
            if key in {"site_id", "available_at"}:
                continue
            a, b = row[key], original[key]
            if (float(a) != float(b) if key in {"ndci", "lat", "lon"} else a != b):
                raise ValueError("Verification mismatch for " + key)
        row["available_at"] = original["available_at"]
        validate(row, SITE)
    if by_id:
        raise ValueError("Unverified scene in control CSV")
    return verified


if __name__ == "__main__":
    log = CONTROL / "AlgaDoc-scenes.csv"
    if not log.exists():
        write_csv(log, LOG_FIELDS, original_rows(CONTROL))
    ok = extract(SITE, date(2018, 1, 1), date(2020, 12, 31), CONTROL, c1_only=True)
    raise SystemExit(0 if ok else 1)
