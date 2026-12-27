"""Audit UTC calendar coverage independently of the live risk calculator."""
import csv
import gzip
import json
import subprocess
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
WEATHER = "5f0e902e0dbcf72790ca1eb745f1d7c52b20b2b7:modules/weather/history/"
URL = ("https://earth-search.aws.element84.com/v1/search?collections=sentinel-2-c1-l2a"
       "&bbox=35.58635,32.81958,35.58835,32.82158"
       "&datetime=2020-01-01T00:00:00Z/2020-12-31T23:59:59Z"
       "&limit=100&fields=+id,+properties.datetime,-assets,-links,-geometry")


def read_table(name):
    raw = subprocess.check_output(["git", "show", WEATHER + name], cwd=ROOT)
    if name.endswith(".gz"):
        raw = gzip.decompress(raw)
    return list(csv.DictReader(raw.decode("utf-8-sig").splitlines()))


def audit():
    hourly = read_table("data/2020/AlgaDoc-weather.csv.gz")
    samples = {r["Date"]: r["Microcystis flos-aquae"] for r in read_table("dataset_ecolevol.csv")
               if r["Date"].startswith("2020-")}
    windows = read_table("data/2020/AlgaDoc-weather-windows.csv")
    complete = {(r["event"], int(r["window_hours"])) for r in windows
                if r["site_id"] == "kinneret-tal-a" and r["quality"] == "complete"}
    fields = ("air_temp_c", "wind_m_s", "wind_from_deg", "precip_mm", "shortwave_w_m2")
    hours = Counter(r["time_utc"] for r in hourly if r["reservoir_id"] == "kinneret"
                    and r["site_id"] == "kinneret-tal-a" and all(r[k] for k in fields))
    with urlopen(URL, timeout=30) as response:
        data = json.load(response)
    scenes = {f["id"]: f["properties"]["datetime"] for f in data["features"]}
    if len(scenes) != data["numberMatched"]:
        raise ValueError("Incomplete scene list. Check pagination.")
    for i in range(366):
        day = (date(2020, 1, 1) + timedelta(days=i)).isoformat()
        ids = sorted(k for k, t in scenes.items() if t[:10] == day)
        yield dict(date_utc=day, weather_hours=sum(hours[f"{day}T{h:02}:00:00Z"] == 1 for h in range(24)),
                   iolr=int(day in samples), biomass_reported=int(bool(samples.get(day))),
                   complete_windows=sum((day, n) in complete for n in (24, 72, 168)),
                   candidates=len(ids), candidate_ids="|".join(ids))


if __name__ == "__main__":
    rows = list(audit())
    with (ROOT / "examples/kinneret-2020.csv").open("w", newline="", encoding="utf8") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print({key: sum(r[key] for r in rows) for key in list(rows[0])[1:-1]})
    print("Scene dates", sum(bool(r["candidates"]) for r in rows))
    print("IOLR matches", [r["date_utc"] for r in rows if r["iolr"] and r["candidates"]])
    print("Biomass matches", [r["date_utc"] for r in rows if r["biomass_reported"] and r["candidates"]])
