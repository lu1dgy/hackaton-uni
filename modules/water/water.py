import requests
import numpy as np
import rasterio
import json
import os
from contextlib import closing, contextmanager
from rasterio.warp import transform
from rasterio.windows import Window
from datetime import datetime, UTC, timedelta
import sqlite3
from pathlib import Path
import argparse

STAC = "https://earth-search.aws.element84.com/v1"
COLLECTION = "sentinel-2-c1-l2a"

SOURCE = "Copernicus Sentinel-2 L2A · Earth Search C1"
ALGORITHM_VERSION = "ndci-v1"


def cache_path():
    directory = os.environ.get("ALGADOC_CACHE_DIR") or "~/.cache/algadoc"
    return Path(directory).expanduser() / "water_cache.sqlite3"


@contextmanager
def _cache_connection():
    path = cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as conn, conn:
        yield conn


def init_cache():
    with _cache_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS scene_cache (
                reservoir_id TEXT NOT NULL,
                lat REAL NOT NULL,
                lon REAL NOT NULL,
                scene_id TEXT NOT NULL,
                algorithm_version TEXT NOT NULL,
                result TEXT NOT NULL,

                PRIMARY KEY (
                    reservoir_id,
                    lat,
                    lon,
                    scene_id,
                    algorithm_version
                )
            )
        """)

def cache_key(point, scene_id):
    return (
        point["reservoir_id"],
        point["lat"],
        point["lon"],
        scene_id,
        ALGORITHM_VERSION
    )

def get_cached_scene(point, scene_id):
    with _cache_connection() as conn:
        row = conn.execute("""
            SELECT result
            FROM scene_cache
            WHERE reservoir_id = ?
              AND lat = ?
              AND lon = ?
              AND scene_id = ?
              AND algorithm_version = ?
        """, cache_key(point, scene_id)).fetchone()

    if row is None:
        return False, None

    return True, json.loads(row[0])

def save_cached_scene(point, scene_id, result):
    with _cache_connection() as conn:
        conn.execute("""
            INSERT OR IGNORE INTO scene_cache
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            *cache_key(point, scene_id),
            json.dumps(result, ensure_ascii=False)
        ))

def get_cached_observations(point):
    init_cache()

    with _cache_connection() as conn:
        rows = conn.execute("""
            SELECT result
            FROM scene_cache
            WHERE reservoir_id = ?
              AND lat = ?
              AND lon = ?
              AND algorithm_version = ?
        """, (
            point["reservoir_id"],
            point["lat"],
            point["lon"],
            ALGORITHM_VERSION
        )).fetchall()

    observations = []

    for row in rows:
        result = json.loads(row[0])

        if result is not None:
            observations.append(result)

    return observations

def utcnow():
    return datetime.now(UTC).isoformat().replace(
        "+00:00", "Z"
    )

def archive_time(point):
    value = point.get("as_of") if isinstance(point, dict) else None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            "Historical requests require as_of with a timezone, "
            "for example 2026-12-27T18:00:00Z."
        )
    return _utc_time(value, "as_of")


def _utc_time(value, field):
    try:
        stamp = datetime.fromisoformat(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"{field} must be a valid ISO 8601 timestamp") from exc
    if stamp.tzinfo is None:
        raise ValueError(f"{field} must include a timezone")
    return stamp.astimezone(UTC)


def search_scenes(point):
    lon = point["lon"]
    lat = point["lat"]

    end = datetime.fromisoformat(
        point["as_of"].replace("Z", "+00:00")
    )
    start = end - timedelta(days=45)

    bbox = [
        max(-180, lon - 0.001),
        max(-90, lat - 0.001),
        min(180, lon + 0.001),
        min(90, lat + 0.001)
    ]

    params = {
        "collections": COLLECTION,
        "bbox": ",".join(map(str, bbox)),
        "datetime": f"{start.isoformat()}/{end.isoformat()}",
        "limit": 50,
        "sortby": "-properties.datetime"
    }

    response = requests.get(
        STAC + "/search",
        params=params,
        timeout=20
    )

    response.raise_for_status()

    payload = response.json()
    scenes = payload["features"]
    count = payload.get("numberMatched")
    if not isinstance(scenes, list) or (count is not None and (
            type(count) is not int or count < len(scenes) or count > 0 and not scenes)):
        raise ValueError("Invalid Earth Search response")

    return scenes

def get_water_area(scene, lon, lat, *, diagnostics=None):
    asset = scene["assets"]["scl"]
    with rasterio.open(asset["href"]) as scl:
        x, y = transform(
            "EPSG:4326",
            scl.crs,
            [lon],
            [lat]
        )

        row, col = scl.index(x[0], y[0])

        window = Window(col - 3, row - 3, 7, 7)
        mask = scl.read(1, window=window, masked=True)

        if mask.shape != (7, 7):
            if diagnostics is not None:
                diagnostics["reason"] = "incomplete_window"
            return None

        if np.ma.getmaskarray(mask).any():
            if diagnostics is not None:
                diagnostics["reason"] = "masked_pixels"
            return None

        if not np.all(mask == 6):
            if diagnostics is not None:
                codes = sorted(int(c) for c in np.unique(mask) if c != 6)
                diagnostics["reason"] = "scl_non_water"
                diagnostics["scl_classes"] = " ".join(map(str, codes))
            return None

        bounds = scl.window_bounds(
            Window(col - 2, row - 2, 5, 5)
        )

        return bounds, scl.crs

def read_band(scene, name, bounds, crs, factor):
    asset = scene["assets"][name]

    with rasterio.open(asset["href"]) as src:

        if src.crs != crs:
            raise ValueError("Unexpected band CRS")

        window = src.window(*bounds)

        coordinates = np.array([
            window.col_off,
            window.row_off,
            window.width,
            window.height
        ])

        if not np.allclose(
            coordinates,
            np.round(coordinates),
            atol=0.000001,
            rtol=0
        ):
            raise ValueError("Band grids are not aligned")

        window = window.round_offsets().round_lengths()

        raw = src.read(1, window=window, masked=True)

        if raw.shape != (5 * factor, 5 * factor):
            raise ValueError("Unexpected band resolution")

        info = asset["raster:bands"][0]

        values = raw.astype(float).filled(np.nan)

        nodata = info.get("nodata")

        if nodata is not None:
            values[values == nodata] = np.nan

        values = (
            values * info["scale"]
            + info.get("offset", 0)
        )

        values[values <= 0] = np.nan

        return values.reshape(
            5, factor, 5, factor
        ).mean(axis=(1, 3))

def water(point):
    """Replay observations already available in the local cache at as_of."""
    as_of = archive_time(point)
    start = as_of - timedelta(days=45)

    cached = get_cached_observations(point)
    observations = []

    cached.sort(
        key=lambda o: datetime.fromisoformat(
            o["observed_at"].replace("Z", "+00:00")
        ),
        reverse=True
    )

    used_days = set()

    for observation in cached:
        observed_at = datetime.fromisoformat(
            observation["observed_at"].replace("Z", "+00:00")
        )

        available_at = datetime.fromisoformat(
            observation["available_at"].replace("Z", "+00:00")
        )

        if not start <= observed_at <= as_of:
            continue

        if available_at > as_of:
            continue

        day = observed_at.astimezone(UTC).date()

        if day in used_days:
            continue

        used_days.add(day)
        observations.append(observation)

        if len(observations) == 2:
            break

    if not observations:
        limitation = "Нет пригодных наблюдений на момент оценки."
        available_at = None
    else:
        available_at = max(
            (o["available_at"] for o in observations),
            key=lambda value: _utc_time(value, "available_at")
        )

        limitation = (
            "NDCI рассчитан для участка 100 × 100 м. "
            "Не подтверждает цветение или наличие токсинов."
        )

        if len(observations) == 1:
            limitation += " Доступно только одно наблюдение."

    return {
        "mode": "archive",
        "source": SOURCE,
        "available_at": available_at,
        "observations": observations,
        "limitation": limitation
    }

def sample(scene, lon, lat, *, diagnostics=None):
    area = get_water_area(scene, lon, lat, diagnostics=diagnostics)

    if area is None:
        return None

    bounds, crs = area

    red = read_band(
        scene, "red", bounds, crs, 2
    )

    edge = read_band(
        scene, "rededge1", bounds, crs, 1
    )

    with np.errstate(divide="ignore", invalid="ignore"):
        ndci = (edge - red) / (edge + red)

    valid_pixels = int(np.isfinite(ndci).sum())

    if valid_pixels < 20:
        if diagnostics is not None:
            diagnostics.update(reason="insufficient_pixels", valid_pixels=valid_pixels)
        return None

    return {
        "observed_at": scene["properties"]["datetime"],
        "metric": "ndci",
        "value": round(float(np.nanmedian(ndci)), 5),
        "unit": "1",
        "valid_pixels": valid_pixels,
        "total_pixels": 25,
        "area_m2": 10000,
        "scene_id": scene["id"],
        "source": (
            f"{STAC}/collections/"
            f"{COLLECTION}/items/{scene['id']}"
        )
    }

def _cached_sample(point, scene):
    scene_id = scene.get("id")
    if not isinstance(scene_id, str) or not scene_id.strip():
        raise ValueError("Missing or invalid scene id")
    cached, result = get_cached_scene(point, scene_id)
    if not cached:
        result = sample(scene, point["lon"], point["lat"])
        if result is not None:
            result["available_at"] = utcnow()
        save_cached_scene(point, scene["id"], result)
        # Parallel requests share the first recorded availability time.
        _, result = get_cached_scene(point, scene["id"])
    return result


def _live_result(observations, limitation, errors, *, empty_reason=None):
    # A failed catalogue query says nothing about the availability of scenes.
    failed_search = bool(errors and errors[0]["stage"] == "search")
    block = {
        "mode": "live",
        "source": SOURCE,
        "source_status": "unavailable" if failed_search else "degraded" if errors else "available",
        "available_at": utcnow(),
        "observations": observations,
        "limitation": limitation,
        "errors": errors,
    }
    if failed_search:
        block["error"] = "search_failed"
    elif not observations:
        block["empty_reason"] = empty_reason
        if errors:
            block["error"] = "read_failed"
    return block


def refresh_water(point):
    init_cache()
    try:
        as_of = utcnow()
        end = _utc_time(as_of, "as_of")
        scenes = search_scenes({**point, "as_of": as_of})
        if not isinstance(scenes, list):
            raise ValueError("Earth Search features must be a list")
        # Validate before reading any imagery. Sort and deduplicate by UTC, even
        # when the source supplies a timezone offset or fractional seconds.
        dated = [(_utc_time(scene["properties"]["datetime"], "datetime"), scene)
                 for scene in scenes]
        if any(not end - timedelta(days=45) <= captured <= end for captured, _ in dated):
            raise ValueError("Earth Search returned a scene outside the requested time window")
        dated.sort(key=lambda pair: pair[0], reverse=True)
    except (requests.RequestException, ValueError, KeyError, TypeError, OSError, OverflowError) as exc:
        return _live_result(
            [], "Earth Search could not return a list of scenes. Try again later.",
            [{"stage": "search", "code": type(exc).__name__}]
        )

    if not dated:
        return _live_result([], "No Sentinel-2 scenes found here in the last 45 days.",
                            [], empty_reason="no_scenes")

    observations = []
    errors = []
    used_days = set()
    with rasterio.Env(
        GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
        GDAL_HTTP_TIMEOUT="15",
        GDAL_HTTP_CONNECTTIMEOUT="6",
        GDAL_HTTP_MAX_RETRY="1"
    ):
        for captured, scene in dated:
            if captured.date() in used_days:
                continue
            try:
                result = _cached_sample(point, scene)
            except (rasterio.errors.RasterioError, ValueError, KeyError,
                    TypeError, IndexError, OSError, AttributeError, OverflowError) as exc:
                detail = {"stage": "scene", "code": type(exc).__name__}
                if isinstance(scene.get("id"), str) and scene["id"].strip():
                    detail["scene_id"] = scene["id"]
                errors.append(detail)
                continue

            if result is None:
                continue
            if not result["observed_at"].endswith("Z"):
                result = {**result, "observed_at": captured.isoformat().replace("+00:00", "Z")}
            observations.append(result)
            used_days.add(captured.date())
            if len(observations) == 2:
                break

    if not observations:
        if errors:
            return _live_result(
                [], f"Some scenes could not be read ({len(errors)}). "
                    "No usable observation was retrieved. Try again later.",
                errors, empty_reason="read_errors"
            )
        return _live_result(
            [], "No usable water samples in the scenes checked over the last 45 days.",
            [], empty_reason="filtered_out"
        )

    limitation = (
        "NDCI covers a 100 × 100 m patch. "
        "It cannot confirm a bloom or the presence of toxins."
    )
    if len(observations) == 1:
        limitation += " Only one observation is available."
    if errors:
        limitation += f" Some scenes could not be read ({len(errors)})."
    return _live_result(observations, limitation, errors)


def fetch(point, historical=False):
    if not (-90 <= point["lat"] <= 90):
        raise ValueError("Invalid latitude")

    if not (-180 <= point["lon"] <= 180):
        raise ValueError("Invalid longitude")

    if not point["reservoir_id"]:
        raise ValueError("Invalid reservoir_id")
    if historical:
        return {
            "request": point,
            "water": water(point)
        }

    result = refresh_water(point)

    return {
        "request": {
            **point,
            "as_of": utcnow()
        },
        "water": result
    }

if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument("input")
    parser.add_argument("--output")
    parser.add_argument("--historical", action="store_true")

    args = parser.parse_args()

    data = json.loads(
        Path(args.input).read_text(encoding="utf-8-sig")
    )

    try:
        if isinstance(data, list):
            if args.historical:
                for index, point in enumerate(data):
                    try:
                        archive_time(point)
                    except ValueError as exc:
                        raise ValueError(f"input[{index}]: {exc}") from exc
            result = [
                fetch(point, historical=args.historical)
                for point in data
            ]
        else:
            result = fetch(data, historical=args.historical)
    except ValueError as error:
        parser.error(str(error))

    output = json.dumps(
        result,
        indent=2,
        ensure_ascii=False
    )

    if args.output:
        Path(args.output).write_text(
            output,
            encoding="utf-8"
        )
    else:
        print(output)
