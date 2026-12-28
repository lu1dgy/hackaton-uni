"""Read-only check of the GitHub branch, public release files and running Python API."""
import argparse
import csv
import datetime as dt
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess

PROJECT = Path(__file__).resolve().parents[2]
BRANCH = "algadoc/production-2026-12-28"
BASE = "https://algadoc.vercel.app"
AUDITS = {
    "archive": "support",
    "optical": "optical-audit",
    "field_samples": "station-import",
    "measurements": "observation-audit",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=PROJECT, timeout=45)


def fetch(path):
    return subprocess.check_output(["curl", "-fsS", "--compressed", "--max-time", "30",
                                    "--retry", "2", BASE + "/" + path], timeout=100)


def check_periods(rows, growth, lakes, counts, issued):
    """Audit the public lake-by-month export independently of the publishing code."""
    by_lake = {r["HydroLAKES"]: r for r in rows}
    require(len(by_lake) == len(rows) and set(by_lake) == {r["hydrolakes"] for r in lakes},
            "Incomplete or duplicate lake IDs in the monthly report")
    require(growth["issued"] == issued and growth["catalogue"]["current"] == len(rows),
            "Growth summary and lake catalogue differ")
    end = dt.date.fromisoformat(issued)
    start = str(end - dt.timedelta(days=30))
    months = [f"{year}-{month:02}" for year in range(2023, end.year + 1)
              for month in range(1, 13) if (year, month) <= (end.year, end.month)]
    observed = recent = days = with_forecast = 0
    for lake in lakes:
        row = by_lake[lake["hydrolakes"]]
        values = [int(row[month]) for month in months]
        n = int(row["since_2023_days"])
        require(sum(values) == n and all(0 <= v <= 31 for v in values)
                and values[-1] <= end.day
                and values.count(0) == int(row["missing_months"])
                and len(values)-values.count(0) == int(row["sampled_months"]),
                f"Inconsistent observation totals for lake {row['HydroLAKES']}")
        require(("2023-01-01" <= row["first"] <= row["last"] <= issued) if n else
                not (row["first"] or row["last"]), "Inconsistent observation dates")
        days += n
        observed += n > 0
        if row["last"] >= start:
            recent += 1
            with_forecast += bool(lake["p14"] or lake["p30"])
    require(observed == counts["observed_since_2023"] == growth["dates"]["current"]["lakes"]
            and days == growth["dates"]["current"]["lake_days"] and recent == counts["water_le30"]
            and with_forecast == growth["last30_with_forecast"], "Observation coverage mismatch")
    for h in ("14", "30"):
        require(sum(int(row["temperature_" + h]) for row in rows) == counts.get("temperature_" + h, 0),
                f"Temperature coverage mismatch at day {h}")
    require(sum(bool(int(r["recent_water_input_14"]) or int(r["recent_water_input_30"])) for r in rows)
            == counts["water_used"], "Fresh water input coverage mismatch")
    return dict(lake_days=days, fresh_with_forecast=with_forecast)


def summarize_kpis(results, counts):
    """Keep current coverage separate from retrospective tests of individual components."""
    def report(name):
        return json.loads(results[f"AlgaDoc-{name}.json"])

    def risk_score(data):
        require(data["lakes"] <= data["n"] and 0 <= data["auc"] <= 1
                and 0 <= data["brier"] <= 1, "Invalid chlorophyll validation report")
        return {key: data[key] for key in ("n", "lakes", "auc", "brier", "season_brier", "skill")}

    def temperature_score(data, control):
        require(0 <= data["mae"] and 0 < data[control], "Invalid temperature report")
        return {key: data[key] for key in ("n", "lakes", "mae", control)}

    output = {}
    for h in ("14", "30"):
        benchmark = report("benchmarks")[h]
        relative = report("relative")[h]
        weather = report("anomalies")["glcd" + h]
        temp = report("water-weather")["temperature" + h]
        row = dict(
            issued_forecasts=counts[h + "_ok"],
            seasonal_cci_geo=risk_score(benchmark["rolling_geographic"]),
            historical_recent_cci_geo=risk_score(benchmark["recent_geographic"]),
            olci_adjustment=dict(enabled=relative["enabled"], geographic=risk_score(relative["geographic"])),
            glcd_weather=dict(enabled=weather["enabled"], geographic=risk_score(weather["geographic"])),
            temperature_cci_geo=temperature_score(temp["geographic"], "seasonal_mae"),
        )
        if "AlgaDoc-aqua-trial.json" in results:
            aqua = report("aqua-trial")[h]
            require(aqua["published"] == counts.get("aqua_temperature_" + h, 0),
                    f"Inconsistent MODIS temperature count for day {h}")
            row["temperature_aqua"] = dict(
                enabled=aqua["enabled"], published=aqua["published"], checked_months=aqua["checked_months"],
                geographic=temperature_score(aqua["geographic"], "weather_mae"))
        output[h] = row
    return output


def verify(revision, kpi=False):
    if revision:
        sha = git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
    else:
        name = "refs/heads/" + BRANCH
        sha = git("ls-remote", "--exit-code", "origin", name).decode().split()[0]
    def local(path):
        return git("show", f"{sha}:AlgaDoc-site/{path}")
    reports = {k: f"AlgaDoc-{s}.json" for k, s in AUDITS.items()}
    assets = [*reports.values(), "AlgaDoc-outlook.csv", "AlgaDoc-coverage.json",
              "AlgaDoc-optical.csv", "outlook.js", "index.html", "taxa.js", "assets/AlgaDoc-taxa.json"]
    published = git("ls-tree", "--name-only", sha + ":AlgaDoc-site/public").decode().splitlines()
    if "AlgaDoc-intake.js" in published:
        assets.extend(["AlgaDoc-intake.js", "AlgaDoc-intake-view.js", "AlgaDoc-intake.css",
                       "AlgaDoc-transport.js", "assets/AlgaDoc-transit-observations.json",
                       "AlgaDoc-coastal.js", "AlgaDoc-coastal.css", "AlgaDoc-operator.html",
                       "outlook.css", "assets/AlgaDoc-outlook.json"])
    if "AlgaDoc-algae.js" in published:
        assets.extend(["AlgaDoc-algae.js", "AlgaDoc-controls.css"])
    if "AlgaDoc-bloom-evidence.json" in git("ls-tree","--name-only",sha+":AlgaDoc-site/public/assets").decode().splitlines():
        assets.append("assets/AlgaDoc-bloom-evidence.json")
    if "AlgaDoc-species.json" in git("ls-tree","--name-only",sha+":AlgaDoc-site/public/assets").decode().splitlines():
        assets.append("assets/AlgaDoc-species.json")
    if "AlgaDoc-bloom.html" in published:
        assets.extend(["AlgaDoc-bloom.html", "AlgaDoc-bloom-model.js", "AlgaDoc-bloom-view.js",
                       "AlgaDoc-bloom.css", "assets/AlgaDoc-bloom.json", "assets/AlgaDoc-bloom-sea.json",
                       "monitoring.css"])
    if "AlgaDoc-periods.csv" in published:
        assets.extend(["AlgaDoc-periods.csv", "AlgaDoc-growth.json"])
    if kpi:
        assets.extend(f"AlgaDoc-{key}.json" for key in ("benchmarks", "relative", "anomalies", "water-weather"))
        if "AlgaDoc-aqua-trial.json" in published:
            assets.append("AlgaDoc-aqua-trial.json")
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = dict(zip(assets, pool.map(fetch, assets)))
    for path, body in results.items():
        require(body == local("public/" + path), f"Different public file: {path} at {sha[:12]}")
    live = json.loads(fetch("api/health"))
    require(live["service"] == "AlgaDoc" and all(live[k] for k in ("water", "weather", "risk", "outlook")),
            "One or more public services are unavailable")
    require(live.get("revision") == sha[:12], f"Expected {sha[:12]}, live {live.get('revision')}")
    for key, path in reports.items():
        require(json.loads(results[path]) == live[key], f"API mismatch: {key}")
    taxa = len(json.loads(local("modules/risk/species.json")))
    require(live["reference_taxa"] == taxa and taxa >= 89, "Taxon catalogue mismatch")
    coverage = json.loads(results["AlgaDoc-coverage.json"])["metrics"]
    require({row["metric"] for row in coverage} >= set(range(1, 14)), "Missing coverage metric")
    def table(path):
        return list(csv.DictReader(io.StringIO(results[path].decode("utf-8-sig"))))
    lakes = table("AlgaDoc-outlook.csv")
    counts = live["archive"]["counts"]
    issued = live["archive"]["issued"]
    require(len(lakes) == len({r["hydrolakes"] for r in lakes}), "Duplicate lake identifier")
    require({r["issue_UTC"] for r in lakes} == {issued}, "Inconsistent issue dates")
    require(issued <= live["server_date"], "Issue date lies in the future")
    for h in ("14", "30"):
        for row in lakes:
            value = row["p" + h]
            require((value != "") == (row["status" + h] == "ok"), "Missing or spurious forecast")
            if value:
                require(0 <= float(value) <= 1, "Invalid probability")
        require(sum(bool(r["p" + h]) for r in lakes) == counts[h + "_ok"], "Horizon total mismatch")
    both = sum(bool(r["p14"] and r["p30"]) for r in lakes)
    neither = sum(not (r["p14"] or r["p30"]) for r in lakes)
    require(both == counts["both"] and neither == counts["unavailable"], "Forecast counts mismatch")
    detail = {}
    if "AlgaDoc-periods.csv" in results:
        detail = check_periods(table("AlgaDoc-periods.csv"), json.loads(results["AlgaDoc-growth.json"]),
                               lakes, counts, issued)
    if kpi:
        detail["kpi"] = summarize_kpis(results, counts)
        detail["season_only"] = counts["season_only"]
        detail["fresh_input_any"] = counts["fresh_any"]
        detail["metrics"] = {row["metric"]: row["lakes"] for row in coverage}
    optical = table("AlgaDoc-optical.csv")
    require(len(optical) == len({(r["HydroLAKES"], r["date_UTC"]) for r in optical})
            == live["optical"]["days"], "Optical count or uniqueness mismatch")
    for row in optical:
        require(row["date_UTC"] <= live["server_date"] and 0 < float(row["coverage"]) <= 1,
                "Invalid optical coverage or observation time")
    # Include sites exercised with cached Aqua and POWER data, plus both availability levels.
    sample_ids = {int(r["hydrolakes"]) for r in lakes if r["hydrolakes"] in {"78", "1414", "16", "805"}}
    for test in (lambda r: r["p14"] and r["p30"], lambda r: not (r["p14"] or r["p30"])):
        sample = next((row for row in lakes if test(row)), None)
        if sample:
            sample_ids.add(int(sample["hydrolakes"]))
    for lake in sorted(sample_ids):
        response = json.loads(fetch(f"api/outlook?lake_id={lake}"))
        require(response["lake_id"] == lake and {w["lead"] for w in response["windows"]} == {14, 30},
                f"Invalid live response for {lake}")
        for window in response["windows"]:
            p = window.get("probability")
            require((p is not None) == (window["status"] == "ok")
                    and (p is None or 0 <= p <= 1), f"Invalid live probability for {lake}")
    return dict(verified_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                revision=sha, version=live["version"], issued=issued, lakes=len(lakes),
                any_forecast=len(lakes)-neither, both=both, using_water=counts["water_used"],
                fresh_water=counts["water_le30"], temperature_14=counts.get("temperature_14", 0),
                temperature_30=counts.get("temperature_30", 0), field_samples=live["field_samples"]["accepted"],
                optical_days=len(optical), optical_lakes=live["optical"]["lakes"], taxa=taxa,
                observed_since_2023=counts["observed_since_2023"], **detail)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", help="Use a specific local Git revision instead of the remote branch tip")
    parser.add_argument("--kpi", action="store_true", help="Also verify and summarize geographic tests")
    args = parser.parse_args()
    print(json.dumps(verify(args.revision, args.kpi), ensure_ascii=False, indent=2 if args.kpi else None))
