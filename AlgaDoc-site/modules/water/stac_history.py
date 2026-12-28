"""Sentinel-2 catalogues and readers for retrospective AlgaDoc analysis."""
import re
from datetime import UTC, datetime, timedelta
from threading import Lock
from urllib.parse import parse_qs, urlsplit

import requests

from . import water

PC = "https://planetarycomputer.microsoft.com/api/stac/v1"
PC_COLLECTION = "sentinel-2-l2a"


def stamp(dt):
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _params(site, start, end, collection):
    lat, lon = site["lat"], site["lon"]
    bbox = (max(-180, lon-.001), max(-90, lat-.001), min(180, lon+.001), min(90, lat+.001))
    return {"collections": collection, "bbox": ",".join(f"{x:.8f}" for x in bbox),
            "datetime": f"{stamp(start)}/{stamp(end)}", "limit": 100}


def _request(endpoint, params):
    response = requests.get(endpoint + "/search", params=params, timeout=(10, 45))
    response.raise_for_status()
    return response.json()


def _checked(features, collection, start, end):
    seen = set()
    for scene in features:
        sid = scene["id"]
        if not isinstance(sid, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", sid) or sid in seen:
            raise ValueError("Invalid or duplicate catalogue item")
        seen.add(sid)
        dt = water._utc_time(scene["properties"]["datetime"], "datetime")
        if not start <= dt <= end or scene["collection"] != collection:
            raise ValueError("Unexpected scene in catalogue")
    return features


def _earth(site, start, end, collection):
    data = _request(water.STAC, _params(site, start, end, collection))
    count, features = data["numberMatched"], data["features"]
    if (not isinstance(features, list) or type(count) is not int or len(features) > count
            or data.get("numberReturned", len(features)) != len(features)):
        raise ValueError("Invalid catalogue count")
    _checked(features, collection, start, end)
    # Earth Search sometimes provides a cursor even for a complete set.
    if count > len(features):
        if not features or end - start <= timedelta(seconds=1):
            raise ValueError("Unresolved catalogue truncation")
        mid = start + (end - start) / 2
        # Both endpoints of a STAC query are inclusive.
        merged = {s["id"]: s for s in _earth(site, start, mid, collection)}
        for s in _earth(site, mid, end, collection):
            if s["id"] in merged and s["properties"]["datetime"] != merged[s["id"]]["properties"]["datetime"]:
                raise ValueError("Inconsistent catalogue item")
            merged[s["id"]] = s
        if len(merged) != count or any(s["id"] not in merged for s in features):
            raise ValueError("Catalogue count changed during subdivision")
        return list(merged.values())
    return features


def catalogue(site, start, end, collection=water.COLLECTION):
    """Earth Search C1. Cover [start, end) in UTC, checking counts on every split."""
    return [s for s in _earth(site, start, end, collection)
            if water._utc_time(s["properties"]["datetime"], "datetime") < end]


def planetary(site, start, end):
    """Planetary Computer paginates by token, with no total on most responses."""
    params = _params(site, start, end, PC_COLLECTION)
    seen = set()
    features = []
    count = None
    while True:
        data = _request(PC, params)
        page = data["features"]
        if (not isinstance(page, list) or type(data["numberReturned"]) is not int
                or data["numberReturned"] != len(page) or not isinstance(data["links"], list)):
            raise ValueError("Incomplete Planetary Computer page")
        if "numberMatched" in data:
            declared = data["numberMatched"]
            if type(declared) is not int or (count is not None and declared != count):
                raise ValueError("Inconsistent Planetary Computer count")
            count = declared
        features.extend(page)
        links = [link for link in data["links"] if link["rel"] == "next"]
        if not links:
            break
        if not page or len(links) != 1 or links[0].get("method", "GET") != "GET":
            raise ValueError("Unexpected continuation")
        token, = parse_qs(urlsplit(links[0]["href"]).query)["token"]
        if token in seen:
            raise ValueError("Repeated page")
        seen.add(token)
        params["token"] = token
    if count is not None and count != len(features):
        raise ValueError("Missing Planetary Computer records")
    return [s for s in _checked(features, PC_COLLECTION, start, end)
            if water._utc_time(s["properties"]["datetime"], "datetime") < end]


def acquisition(scene):
    # Product processing dates, timestamps and IDs can differ between providers.
    # Use spacecraft, absolute orbit and MGRS tile, independent of processing baseline.
    p = scene["properties"]
    take = p["s2:datatake_id"].split("_")
    tile = p.get("s2:mgrs_tile") or p["grid:code"].removeprefix("MGRS-")
    if not (re.fullmatch(r"GS2[A-Z]", take[0]) and take[2].isdigit()
            and re.fullmatch(r"\d{1,2}[A-Z]{3}", tile)):
        raise ValueError("Invalid Sentinel-2 acquisition key")
    return f"{take[0]}-{take[2].zfill(6)}-{tile.zfill(5)}"


_tokens = {}
_lock = Lock()


def _signed(url):
    """Get a short-lived public token in memory only, never put it in exports."""
    parsed = urlsplit(url)
    match = re.fullmatch(r"(sentinel2l2a[0-9]*)\.blob\.core\.windows\.net", parsed.netloc)
    if (not match or parsed.scheme != "https" or parsed.query
            or not parsed.path.startswith("/sentinel2-l2/")):
        raise ValueError("Unexpected Sentinel asset")
    account = match[1]
    with _lock:
        if account not in _tokens or _tokens[account][0] <= datetime.now(UTC) + timedelta(minutes=2):
            r = requests.get("https://planetarycomputer.microsoft.com/api/sas/v1/token/"
                             + account + "/sentinel2-l2", timeout=20)
            r.raise_for_status()
            data = r.json()
            _tokens[account] = water._utc_time(data["msft:expiry"], "expiry"), data["token"]
        return url + "?" + _tokens[account][1]


def for_sampling(scene):
    if scene.get("_provider") != "planetary":
        return scene
    # Older MPC items lack raster:bands. Sentinel L2A PB >= 04.00 adds
    # 1000 DN to reflectance values. Zero remains nodata in all baselines.
    pb = float(scene["properties"]["s2:processing_baseline"])
    assets = {}
    for key, band in (("scl", "SCL"), ("red", "B04"), ("rededge1", "B05")):
        asset = scene["assets"][band]
        meta = {"nodata": 0, "scale": .0001, "offset": -.1 if pb >= 4 else 0}
        meta.update(asset.get("raster:bands", [{}])[0])
        assets[key] = {"href": _signed(asset["href"]), "raster:bands": [meta]}
    return {**scene, "assets": assets}
