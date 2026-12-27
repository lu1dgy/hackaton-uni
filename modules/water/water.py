import requests
import numpy as np
import rasterio
import json
from rasterio.warp import transform
from rasterio.windows import Window
from datetime import datetime, UTC, timedelta
import sqlite3
from pathlib import Path
import argparse

STAC = "https://earth-search.aws.element84.com/v1"
COLLECTION = "sentinel-2-c1-l2a"

CACHE_PATH = Path(__file__).with_name(
    "water_cache.sqlite3"
)

ALGORITHM_VERSION = "ndci-v1"

def init_cache():
    with sqlite3.connect(CACHE_PATH) as conn:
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
    with sqlite3.connect(CACHE_PATH) as conn:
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
    with sqlite3.connect(CACHE_PATH) as conn:
        conn.execute("""
            INSERT OR IGNORE INTO scene_cache
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            *cache_key(point, scene_id),
            json.dumps(result, ensure_ascii=False)
        ))

def get_cached_observations(point):
    init_cache()

    with sqlite3.connect(CACHE_PATH) as conn:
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

    scenes = response.json()["features"]

    scenes.sort(
        key=lambda scene: scene["properties"]["datetime"],
        reverse=True
    )

    return scenes

def get_water_area(scene, lon, lat):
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
            return None

        if np.ma.getmaskarray(mask).any():
            return None

        if not np.all(mask == 6):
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
    as_of = datetime.fromisoformat(
        point["as_of"].replace("Z", "+00:00")
    )

    if as_of.tzinfo is None:
        raise ValueError("as_of must include a timezone")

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
            o["available_at"] for o in observations
        )

        limitation = (
            "NDCI рассчитан для участка 100 × 100 м. "
            "Не подтверждает цветение или наличие токсинов."
        )

        if len(observations) == 1:
            limitation += " Доступно только одно наблюдение."

    return {
        "mode": "archive",
        "source": "Copernicus Sentinel-2 L2A · Earth Search C1",
        "available_at": available_at,
        "observations": observations,
        "limitation": limitation
    }

def sample(scene, lon, lat):
    area = get_water_area(scene, lon, lat)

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

def refresh_water(point):
    init_cache()

    observations = []
    errors = []

    query_point = {
        **point,
        "as_of": utcnow()
    }

    try:
        scenes = search_scenes(query_point)

        with rasterio.Env(
            GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
            GDAL_HTTP_TIMEOUT="15",
            GDAL_HTTP_CONNECTTIMEOUT="6",
            GDAL_HTTP_MAX_RETRY="1"
        ):
            for scene in scenes:
                day = scene["properties"]["datetime"][:10]

                if any(
                    o["observed_at"][:10] == day
                    for o in observations
                ):
                    continue

                try:
                    cached, result = get_cached_scene(
                        point,
                        scene["id"]
                    )

                    if not cached:
                        result = sample(
                            scene,
                            point["lon"],
                            point["lat"]
                        )

                        if result is not None:
                            result["available_at"] = utcnow()

                        save_cached_scene(
                            point,
                            scene["id"],
                            result
                        )

                        _, result = get_cached_scene(
                            point,
                            scene["id"]
                        )

                except (
                    rasterio.errors.RasterioError,
                    ValueError,
                    KeyError,
                    OSError
                ) as error:
                    errors.append(type(error).__name__)
                    continue

                if result is None:
                    continue

                observations.append(result)

                if len(observations) == 2:
                    break

    except (
        requests.RequestException,
        ValueError,
        KeyError
    ) as error:
        errors.append(type(error).__name__)

    limitation = (
        "NDCI рассчитан для участка 100 × 100 м. "
        "Не подтверждает цветение или наличие токсинов."
    )

    if len(observations) == 0:
        limitation += " Нет пригодных наблюдений за 45 дней."

    elif len(observations) == 1:
        limitation += " Доступно только одно наблюдение."

    if errors:
        limitation += f" Ошибок чтения: {len(errors)}."

    return {
        "mode": "live",
        "source": "Copernicus Sentinel-2 L2A · Earth Search C1",
        "available_at": utcnow(),
        "observations": observations,
        "limitation": limitation
    }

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

    if isinstance(data, list):
        result = [
            fetch(point, historical=args.historical)
            for point in data
        ]
    else:
        result = fetch(data, historical=args.historical)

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
        