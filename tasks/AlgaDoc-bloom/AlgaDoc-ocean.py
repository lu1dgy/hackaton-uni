"""Match Friday 12 UTC GOFS surface analyses to the five FWC stations. No credentials required."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

import numpy as np

BASE = "https://tds.hycom.org/thredds/dodsC/GLBy0.08/expt_93.0"
MODEL = "https://www.hycom.org/dataserver/gofs-3pt1/analysis"
ASSETS = Path(__file__).resolve().parents[2] / "design/globe/assets"
EPOCH = datetime(2000, 1, 1)
FIELDS = ["water_temp", "water_u", "water_v"]


def fetch(cache, name, suffix):
    path = cache / name
    if not path.exists():
        with urlopen(BASE + quote(suffix, safe="?&=.,:/"), timeout=120) as resp:
            raw = resp.read()
        if not raw.startswith(b"Dataset {") or b"Error {" in raw:
            raise ValueError(raw[:160])
        path.write_bytes(raw)
    return path.read_text()


def fridays(cache):
    raw = fetch(cache, "time.txt", ".ascii?time[0:1:16808]")
    hours = np.fromstring(raw.split("time[16809]\n")[-1], sep=",")
    assert len(hours) == 16809
    dates = [EPOCH + timedelta(hours=h) for h in hours]
    weeks = [i for i, d in enumerate(dates) if d.weekday() == 4 and d.hour == 12]
    groups = []
    # Actual time coordinates are irregular. Break at missing time steps.
    for i in weeks:
        if not groups or i - groups[-1][-1] != 56 or len(groups[-1]) >= 24:
            groups.append([])
        groups[-1].append(i)
    return groups


def read_grid(cache, indices):
    tail = f"[{indices[0]}:56:{indices[-1]}][0][2660:1:2694][3463:1:3473]"
    data = fetch(cache, f"{indices[0]}.txt", ".ascii?" + ",".join(k + tail for k in ["water_u", "water_v", "water_temp"]))
    def axis(field, name):
        line = data.split(f"{field}.{name}[", 1)[1].splitlines()[1]
        return np.fromstring(line, sep=",")
    coords = {k: axis("water_u", k) for k in ["time", "lat", "lon", "depth"]}
    assert coords["depth"].tolist() == [0]
    fields = []
    n = len(indices)
    for field in FIELDS:
        assert all(np.array_equal(axis(field, k), a) for k, a in coords.items())
        marker = f"{field}.{field}[{n}][1][35][11]\n"
        lines = data.split(marker)[1].splitlines()[:n * 35]
        values = np.array([np.fromstring(line.split("], ", 1)[1], sep=",") for line in lines]).reshape(n, 35, 11)
        # Scale and offset from the source .das. Temperature in °C and vector in m/s.
        fields.append(np.where(values == -30000, np.nan, values / 1000 + (20 if field == "water_temp" else 0)))
    dates = [EPOCH + timedelta(hours=h) for h in coords["time"]]
    assert len(dates) == n and all(d.weekday() == 4 and d.hour == 12 for d in dates)
    return dates, coords["lat"], coords["lon"] - 360, np.stack(fields, axis=-1)


def main(cache):
    cache.mkdir(parents=True, exist_ok=True)
    book = json.loads((ASSETS / "AlgaDoc-bloom.json").read_bytes())
    series = [s for s in book["stations"] if s.get("species") == "M01"]
    out = {}
    with ThreadPoolExecutor(2) as executor:
        for dates, lat, lon, cube in executor.map(lambda ix: read_grid(cache, ix), fridays(cache)):
            for station in series:
                key = station["id"]
                if key not in out:
                    # Choose once on the first field, without looking at later cell counts.
                    y, x = station["coords"]
                    arc = np.sin(np.deg2rad((lat[:, None] - y) / 2)) ** 2 + np.cos(np.deg2rad(lat[:, None])) * np.cos(np.deg2rad(y)) * np.sin(np.deg2rad((lon - x) / 2)) ** 2
                    dist = 12742 * np.arcsin(np.sqrt(arc))
                    wet = np.isfinite(cube[0]).all(axis=-1)
                    i, j = np.unravel_index(np.argmin(np.where(wet, dist, np.inf)), dist.shape)
                    assert wet[i, j] and dist[i, j] <= 10
                    out[key] = dict(id=key, coords=[round(float(lat[i]), 4), round(float(lon[j]), 4)],
                                    km=round(float(dist[i, j]), 2), source="HYCOM + NCODA GOFS 3.1, experiment 93.0",
                                    url=MODEL, columns=["date", "gridTemp", "east", "north"], rows=[])
                point = out[key]
                i, j = np.argmin(abs(lat - point["coords"][0])), np.argmin(abs(lon - point["coords"][1]))
                for date, values in zip(dates, cube[:, i, j, :]):
                    if np.isfinite(values).all():
                        point["rows"].append([date.date().isoformat(), *np.round(values, 3).tolist()])
    for key, point in out.items():
        ds = [v[0] for v in point["rows"]]
        assert ds == sorted(set(ds))
        print(key, point["coords"], point["km"], len(ds), ds[0], ds[-1])
    (ASSETS / "AlgaDoc-bloom-sea.json").write_text(json.dumps(out, separators=(",", ":"), allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    main(parser.parse_args().cache / "surface")
