"""Reproduce the dated AlgaDoc review tables offline with Python's standard library."""
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from statistics import fmean
import csv
import json
import math
import re
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs" / "evidence"
ASSETS = ROOT / "design" / "globe" / "assets"


def check(condition, context):
    if not condition:
        raise ValueError(context)


def read(folder, file):
    return json.loads((folder / file).read_text(encoding="utf-8"))


def table(file):
    with (EVIDENCE / file).open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def loss(rows, field):
    return fmean((float(r[field]) - int(r["high"])) ** 2 for r in rows)


def stations():
    groups = defaultdict(list)
    keys = set()
    for row in table("AlgaDoc-weeks.csv"):
        if row["series"] != "standard":
            continue
        site, lead = row["site"], int(row["lead_days"])
        issue = date.fromisoformat(row["issued"])
        key = site, lead, issue
        check(key not in keys, ("Duplicate issue", key))
        keys.add(key)
        start = issue + timedelta(days=lead)
        end = start + timedelta(days=6)
        check(row["last_input"] <= row["issued"], ("Input date", key))
        check(row["window_start"] == start.isoformat() and row["window_end"] == end.isoformat(), key)
        check(start <= date.fromisoformat(row["sample"]) <= end, ("Sample window", key))
        check(row["high"] in ("0", "1") and row["previous_high"] in ("0", "1"), key)
        check(all(0 <= float(row[f]) <= 1 for f in ("probability", "season")), key)
        groups[lead, site].append(row)
    reports = table("AlgaDoc-Station-tests.csv")
    summary = {(int(r["Lead days"]), r["Station ID"]): r for r in reports}
    check(len(summary) == len(reports) == 54 and groups.keys() == summary.keys(), "Station coverage")
    expected = {7: (2311, 335, 2566, 14, 18), 14: (2242, 319, 2617, 14, 18), 30: (2088, 277, 2728, 9, 18)}
    for lead, reference in expected.items():
        n = high = missing = baseline = last = below = rises = wins = 0
        for key, rows in groups.items():
            if key[0] != lead:
                continue
            record = summary[key]
            check(len(rows) == int(record["Test weeks"]), key)
            hits = sum(int(r["high"]) for r in rows)
            check(hits == int(record["High samples"]), key)
            for field, label in (("probability", "Brier"), ("season", "Seasonal Brier"),
                                 ("previous_high", "Last status Brier")):
                # The exported weekly probabilities and scores are rounded separately.
                check(math.isclose(loss(rows, field), float(record[label]), abs_tol=1.1e-6), (key, label))
            n += len(rows)
            high += hits
            missing += int(record["Missing weeks"])
            baseline += loss(rows, "probability") < loss(rows, "season")
            last += loss(rows, "probability") < loss(rows, "previous_high")
            subset = [r for r in rows if r["previous_high"] == "0"]
            below += len(subset)
            rises += sum(int(r["high"]) for r in subset)
            wins += bool(subset) and loss(subset, "probability") < loss(subset, "season")
        check((n, high, missing, baseline, last) == reference, ("Station totals", lead))
        if lead == 14:
            check((below, rises, wins) == (1898, 190, 12), "New rises at 14 days")
        print(f"+{lead} days | {n} scored | {high} high | {missing} unmatched | {baseline}/18 beat season")
    for filename, site in [("Kinneret", "kinneret"), ("Sainte-Flavie", "hamp10")]:
        case = read(EVIDENCE, f"AlgaDoc-{filename}.json")["estimate"]
        row, = [r for r in groups[14, site] if r["issued"] == case["issue"]]
        check(row["sample"] == case["observed"]["date"], filename)
        check(abs(float(row["probability"]) - case["probability"]) < 1e-6, filename)
        check(row["previous_high"] == row["high"] == "1", filename)
    high_rows = [r for r in groups[14, "hamp10"] if r["high"] == "1"]
    leaders = sum(r["predicted_leader_if_high"] == r["observed_leader_if_high"] for r in high_rows)
    check((leaders, len(high_rows)) == (19, 50), "Sainte-Flavie composition")


def coverage():
    atlas = read(ASSETS, "AlgaDoc-outlook.json")
    check(atlas["issued"] == "2026-12-28", "Review applies to the 28 December 2026 issue")
    lakes = atlas["catalogue"].values()
    counts = Counter((r[9] == "ok", r[10] == "ok") for r in lakes)
    check(counts == {(True, True): 1343, (True, False): 49, (False, True): 33, (False, False): 7470}, counts)
    for row in lakes:
        for index in (0, 1):
            if row[9 + index] == "ok":
                check(0 <= row[7 + index] <= 1, ("Lake probability", row[0]))
    taxa = read(ASSETS, "AlgaDoc-taxa.json")
    check(len(taxa) == len(table("AlgaDoc-89-taxa.csv")) == 89, "Taxon library")
    observed = read(ASSETS, "AlgaDoc-occurrences.json")
    check((sum(map(len, observed["lakes"].values())), len(observed["lakes"]), len(observed["names"])) ==
          (6676, 379, 20), "Dated observations")
    sites = read(ASSETS, "AlgaDoc-species.json")["stations"]
    check(Counter(s["medium"] for s in sites) == {"lake": 20, "sea": 26}, "Station coverage")
    audit = read(EVIDENCE, "AlgaDoc-accuracy.json")
    for lead, expected in [("14", (600, 127, 0.17242, 0.16625)), ("30", (480, 110, 0.16884, 0.16207))]:
        test = audit[lead]["splits"]["geographic_2022"]["olci_vs_season"]
        check((test["weeks"], test["lakes"], round(test["reference_brier"], 5),
               round(test["candidate_brier"], 5)) == expected, ("OLCI audit summary", lead))
    print(f"{len(lakes)} lake records | {len(lakes)-counts[False,False]} with estimates | {len(sites)} stations | {len(taxa)} taxa")


def links():
    total = 0
    for page in [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]:
        text = page.read_text(encoding="utf-8")
        paths = re.findall(r"\]\((<[^>]+>|[^)\s]+)\)", text) + re.findall(r'(?:src|srcset)="([^"]+)"', text)
        for path in paths:
            url = urlsplit(path.strip("<>"))
            if url.scheme in ("https", "http", "mailto"):
                continue
            target = (page.parent / unquote(url.path)).resolve() if url.path else page
            check(target.is_relative_to(ROOT) and target.exists(), ("Broken relative link", page.name, path))
            if url.fragment and target.suffix == ".md":
                heads = re.findall(r"^#+ (.*)$", target.read_text(encoding="utf-8"), flags=re.M)
                check(url.fragment in {h.lower().replace(" ", "-") for h in heads}, (page.name, path))
            total += 1
    print(f"{total} local documentation links checked")


if __name__ == "__main__":
    stations()
    coverage()
    links()
