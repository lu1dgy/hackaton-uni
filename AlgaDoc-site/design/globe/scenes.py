"""Read a dated Sentinel-2 C1 L2A true-colour scene for the AlgaDoc terrain.

The incoming scene ID identifies one acquisition and one tile. Other dates and
neighbouring tiles are never used to fill missing coverage. Coordinates are
WGS84 outer edges, with north at the top. The PNG is RGBA, not a cloud mask.
"""
import base64
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import Future
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qsl

COLLECTION = "sentinel-2-c1-l2a"
ITEMS = f"https://earth-search.aws.element84.com/v1/collections/{COLLECTION}/items/"
BUCKET = f"https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/{COLLECTION}"
SCENE = re.compile(r"S2[ABC]_T(0[1-9]|[1-5][0-9]|60)([C-HJ-NP-X])([A-HJ-NP-Z][A-HJ-NP-V])_([0-9]{8}T[0-9]{6})_L2A")
EDGES = ("west", "south", "east", "north")
SIZE = 1024
TIMEOUT = 45
MAX_JSON = 6 * 1024**2
CACHE_LIMIT = 96 * 1024**2
LOCK = threading.Lock()
PENDING = {}


class NoCoverage(Exception):
    """A valid request for a missing tile or an area without pixels."""


def parameters(query):
    if len(query) > 512:
        raise ValueError
    values = dict(parse_qsl(query, strict_parsing=True, max_num_fields=5))
    if set(values) != {"scene", *EDGES}:
        raise ValueError
    scene = values["scene"]
    match = SCENE.fullmatch(scene)
    if not match:
        raise ValueError
    datetime.strptime(match[4], "%Y%m%dT%H%M%S")
    if any("_" in values[k] or not values[k].isascii() for k in EDGES):
        raise ValueError
    bounds = {k: round(float(values[k]), 10) for k in EDGES}
    w, s, e, n = bounds.values()
    # The UI may unwrap one side at the dateline, consistent with its terrain.
    if -180 <= e < w <= 180:
        bounds["east"] = e = e + 360
    if not (-240 <= w < e <= 240 and -90 <= s < n <= 90 and
            0.000001 <= e - w <= 60 and 0.000001 <= n - s <= 60):
        raise ValueError
    return scene, bounds


def metadata(scene):
    import requests

    # Do not pass client-supplied URLs or arbitrary catalogue hrefs into GDAL.
    zone, band, square, stamp = SCENE.fullmatch(scene).groups()
    year, month = stamp[:4], int(stamp[4:6])
    href = f"{BUCKET}/{int(zone)}/{band}/{square}/{year}/{month}/{scene}/TCI.tif"
    with requests.get(ITEMS + scene, timeout=(5, 10), stream=True, allow_redirects=False) as r:
        if r.status_code == 404:
            raise NoCoverage("Scene not found.")
        if r.status_code != 200:
            raise ValueError
        data = bytearray()
        for chunk in r.iter_content(65536):
            data.extend(chunk)
            if len(data) > 512 * 1024:
                raise ValueError
    item = json.loads(data)
    asset = item["assets"]["visual"]
    observed = item["properties"]["datetime"]
    if (item["id"] != scene or item["collection"] != COLLECTION or asset["href"] != href or
            asset["proj:shape"] != [10980, 10980] or not 0 < asset["file:size"] <= 512 * 1024**2 or
            not observed.endswith("Z")):
        raise ValueError
    datetime.fromisoformat(observed)
    return href, observed, item["bbox"]


def render(scene, bounds):
    import numpy as np
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.io import MemoryFile
    from rasterio.transform import Affine, from_bounds
    from rasterio.warp import reproject, transform_bounds
    from rasterio.windows import Window

    href, observed, footprint = metadata(scene)
    edges = tuple(bounds[k] for k in EDGES)
    w, s, e, n = edges
    left, bottom, right, top = footprint
    if (s >= top or n <= bottom or
            (left < right and not any(w < right + shift and e > left + shift
                                      for shift in (-360, 0, 360)))):
        raise NoCoverage("The requested area does not intersect this tile.")
    # Restrict remote reads to the pinned HTTPS TIFF. No sidecar probes.
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT="13",
                      GDAL_HTTP_CONNECTTIMEOUT="5", GDAL_HTTP_MAX_RETRY="0",
                      GDAL_CACHEMAX=32 * 1024**2, CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif"), \
            rasterio.open(href, driver="GTiff") as src:
        if src.shape != (10980, 10980) or src.dtypes != ("uint8",) * 3 or src.nodata != 0:
            raise ValueError
        projected = transform_bounds("EPSG:4326", src.crs, *edges)
        window = src.window(*projected)
        tile = Window(0, 0, src.width, src.height)
        if not rasterio.windows.intersect(window, tile):
            raise NoCoverage("The requested area does not intersect this tile.")
        window = window.intersection(tile)
        # Request a decimated read so GDAL can fetch just the needed COG
        # overview blocks. Limit the intermediate array to twice the output.
        ratio = max(window.width, window.height) / SIZE
        factor = max(d for d in [1, *src.overviews(1)] if d <= max(1, ratio))
        h, w = math.ceil(window.height / factor), math.ceil(window.width / factor)
        if not (0 < w <= 2 * SIZE and 0 < h <= 2 * SIZE):
            raise ValueError
        rgb = src.read(window=window, out_shape=(3, h, w), resampling=Resampling.bilinear)
        transform = src.window_transform(window) * Affine.scale(window.width / w, window.height / h)
        crs = src.crs

    # Reproject the intersecting window into the FULL requested rectangle.
    # Using the clipped window as the destination would stretch partial tiles.
    rgba = np.zeros((4, SIZE, SIZE), dtype="uint8")
    reproject(rgb, rgba, src_transform=transform, src_crs=crs, src_nodata=0,
              dst_transform=from_bounds(*edges, SIZE, SIZE), dst_crs="EPSG:4326",
              dst_alpha=4, resampling=Resampling.bilinear, warp_mem_limit=32)
    count = int(np.count_nonzero(rgba[3]))
    if not count:
        raise NoCoverage("No image data in the requested area.")
    with MemoryFile() as mem:
        with mem.open(driver="PNG", width=SIZE, height=SIZE, count=4, dtype="uint8") as dst:
            dst.write(rgba)
        image = base64.b64encode(mem.read()).decode("ascii")
    return dict(scene_id=scene, observed_at=observed, source=ITEMS + scene, bounds=bounds,
                partial=count < SIZE * SIZE, coverage=count / (SIZE * SIZE),
                width=SIZE, height=SIZE, image=image)


def generate(scene, bounds):
    # A separate process enforces a deadline even inside native GDAL and
    # network calls. Workers only return a bounded PNG and its provenance.
    try:
        process = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve())],
                                 input=json.dumps([scene, bounds]).encode(), capture_output=True,
                                 timeout=TIMEOUT, check=True)
        if len(process.stdout) > MAX_JSON:
            raise ValueError
        result = json.loads(process.stdout)
        if "error" in result:
            return 404, result
        return 200, result
    except subprocess.TimeoutExpired:
        return 504, {"error": "Satellite scene timed out."}
    except (subprocess.CalledProcessError, OSError, ValueError):
        return 502, {"error": "Cannot read this satellite scene."}


def cached(path, scene, bounds):
    try:
        if not path.is_file() or path.stat().st_size > MAX_JSON:
            return None
        value = json.loads(path.read_bytes())
        if (value["scene_id"] == scene and value["bounds"] == bounds and
                value["width"] == value["height"] == SIZE and value["image"].startswith("iVBORw0KGgo")):
            os.utime(path, None)
            return value
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return None


def store(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False)
    try:
        with tmp:
            json.dump(value, tmp)
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    files = sorted(path.parent.glob("rgb-*.json"), key=lambda p: p.stat().st_mtime_ns, reverse=True)
    size = 0
    for i, file in enumerate(files):
        size += file.stat().st_size
        if size > CACHE_LIMIT or i >= 48:
            file.unlink(missing_ok=True)


def lookup(query, cache_dir=None):
    """Handle GET /scenes?scene=...&west=...&south=...&east=...&north=..."""
    try:
        scene, bounds = parameters(query)
    except (TypeError, ValueError, OverflowError):
        return 400, {"error": "Expected a Sentinel-2 L2A scene ID and WGS84 bounds."}
    key = hashlib.sha256(json.dumps([scene, bounds, SIZE]).encode()).hexdigest()
    folder = Path(cache_dir) if cache_dir else Path.home() / ".cache" / "algadoc"
    path = folder / "scenes" / f"rgb-{key}.json"
    with LOCK:
        value = cached(path, scene, bounds)
        if value is not None:
            return 200, value
        pending = PENDING.get(key)
        if pending is None:
            if len(PENDING) >= 2:
                return 503, {"error": "Two satellite scenes are already loading. Please retry."}
            PENDING[key] = Future()
    if pending is not None:
        try:
            return pending.result(timeout=TIMEOUT + 2)
        except TimeoutError:
            return 504, {"error": "Satellite scene timed out."}

    result = 502, {"error": "Cannot read this satellite scene."}
    try:
        result = generate(scene, bounds)
        return result
    finally:
        with LOCK:
            if result[0] == 200:
                try:
                    store(path, result[1])
                except OSError:
                    pass  # A read-only cache must not prevent viewing a scene.
            PENDING.pop(key).set_result(result)


if __name__ == "__main__":
    scene, bounds = json.load(sys.stdin)
    try:
        print(json.dumps(render(scene, bounds)))
    except NoCoverage as exc:
        print(json.dumps({"error": str(exc)}))
