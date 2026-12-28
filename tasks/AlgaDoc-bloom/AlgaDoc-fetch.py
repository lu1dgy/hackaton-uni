"""Fetch the public data behind AlgaDoc's 28 December 2026 station snapshot, with a resumable cache."""
import argparse
from datetime import date, timedelta
import gzip
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

FLORIDA = {
    12: "Historic_Harmful_Algal_Bloom_Events_2015___2023",
    7: "Recent_Harmful_Algal_Bloom__HAB__Events_2024_present",
}
STATIONS = {"": (27.12332, -82.47122), "pass": (27.33375, -82.57938), "boca": (26.80562, -82.27415),
            "venice": (27.10034, -82.46089), "pier": (27.61330, -82.7391)}
RIVER = {
    "00300": "0bc8d5a93f104f3cbe14a68260bb0c1a", "99133": "10b9186271e44abe96bdbaf4c8b78965",
    "00010": "113047af1cfa4cc5ac8ba454fabe87de", "72443": "514844cc4e6d42b3a078c505e7787a58",
    "63680": "b6cc344d4ced45ccae12841c18399dad", "72255": "e6bb64ca251a4c93a86ed007d14f7f46",
    "32316": "f2d656e9109047b2a73d01d7e0efcf7d",
}


def read(url, **params):
    with urlopen(url + ("?" + urlencode(params) if params else ""), timeout=100) as response:
        return response.read()


def data(url, **params):
    obj = json.loads(read(url, **params))
    if obj.get("error"):
        raise ValueError(obj["error"])
    return obj


def canada(cache):
    path = cache / "PMAN.zip"
    if not path.exists():
        raw = read("https://api-proxy.edh-cde.dfo-mpo.gc.ca/catalogue/records/ccbffcfc-d81d-438a-ab1c-08df0e7525d8/attachments/PMAN.zip")
        if not raw.startswith(b"PK"):
            raise ValueError("Expected the HAMP archive.")
        path.write_bytes(raw)
    path = cache / "cangeo.json"
    if not path.exists():
        results = data("https://egisp.dfo-mpo.gc.ca/arcgis/rest/services/open_data_donnees_ouvertes/pman/MapServer/0/query",
                       f="json", where="1=1", returnGeometry="false", outFields="*", orderByFields="FID")
        path.write_text(json.dumps(results))


def florida(cache):
    for layer, dataset in FLORIDA.items():
        endpoint = f"https://gis.myfwc.com/mapping/rest/services/Open_Data/{dataset}/MapServer/{layer}/query"
        offset = 0
        while True:
            path = cache / f"fwc{layer}_{offset}.json"
            if not path.exists():
                results = data(endpoint, f="json", where="SAMPLE_DATE < DATE '2026-12-18' AND LATITUDE BETWEEN 26 AND 28 AND LONGITUDE BETWEEN -83 AND -82",
                               returnGeometry="false", outFields="*", resultRecordCount=2000,
                               resultOffset=offset, orderByFields="OBJECTID")
                rows = [f["attributes"] for f in results["features"]]
                path.write_text(json.dumps(rows))
            else:
                rows = json.loads(path.read_bytes())
            if len(rows) < 2000:
                break
            offset += len(rows)
    for station, (lat, lon) in STATIONS.items():
        path = cache / (station + "met.json")
        if not path.exists():
            obj = data("https://archive-api.open-meteo.com/v1/archive", latitude=lat, longitude=lon,
                       start_date="2015-01-01", end_date="2026-12-20", models="era5",
                       daily="temperature_2m_mean,precipitation_sum,shortwave_radiation_sum,wind_speed_10m_mean")
            path.write_text(json.dumps(obj))
        path = cache / (station + "sea.json")
        if not path.exists():
            obj = data("https://marine-api.open-meteo.com/v1/marine", latitude=lat, longitude=lon,
                       start_date="2022-01-01", end_date="2026-12-26" if station else "2026-12-27",
                       hourly="sea_surface_temperature,ocean_current_velocity,ocean_current_direction", cell_selection="sea")
            path.write_text(json.dumps(obj))


def river(cache):
    (cache / "freeport").mkdir(exist_ok=True)
    for i in range(19):
        start = date(2020, 1, 1) + timedelta(days=i * 90)
        stop = start + timedelta(days=89)
        for key, series in RIVER.items():
            path = cache / "freeport" / f"{key}-{start}.csv.gz"
            if path.exists():
                continue
            raw = read("https://api.waterdata.usgs.gov/ogcapi/v0/collections/continuous/items", f="csv",
                       time_series_id=series, datetime=f"{start}T00:00:00Z/{stop}T23:59:59Z", limit=10000)
            if not raw.startswith(b"x,y,") or raw.count(b"\n") > 10000:
                raise ValueError("Unexpected or truncated USGS series " + key)
            path.write_bytes(gzip.compress(raw))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--source", choices=["canada", "florida", "river"], action="append")
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    for download in (canada, florida, river):
        if not args.source or download.__name__ in args.source:
            print(download.__name__, flush=True)
            download(args.cache)
