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
from contextlib import closing

STAC = "https://earth-search.aws.element84.com/v1"
COLLECTION = "sentinel-2-c1-l2a"

CACHE_PATH = Path(__file__).with_name(
    "water_cache.sqlite3"
)

ALGORITHM_VERSION = "ndci-v1"

def init_cache():
    with closing(sqlite3.connect(CACHE_PATH)) as conn, conn:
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
    with closing(sqlite3.connect(CACHE_PATH)) as conn, conn:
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
    with closing(sqlite3.connect(CACHE_PATH)) as conn, conn:
        conn.execute("""
            INSERT OR IGNORE INTO scene_cache
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            *cache_key(point, scene_id),
            json.dumps(result, ensure_ascii=False)
        ))

def get_cached_observations(point):
    init_cache()

    with closing(sqlite3.connect(CACHE_PATH)) as conn, conn:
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
    value = point.get("as_of")
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            "Historical requests require as_of (ISO 8601 with timezone, "
            "for example 2026-12-27T18:00:00Z); the archive uses only "
            "observations available at that time."
        )
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("as_of must be a valid ISO 8601 timestamp") from error
    if result.tzinfo is None:
        raise ValueError("as_of must include a timezone")
    return result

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
        limitation = (
            "Нет пригодных наблюдений в локальном архиве на момент оценки. "
            "Архивный режим не загружает снимки из сети; "
            "на новой машине кэш может быть пустым."
        )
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
        if not isinstance(scenes, list):
            raise ValueError("Earth Search features must be a list")
        for scene in scenes:
            if not isinstance(scene.get("properties", {}).get("datetime"), str):
                raise ValueError("Earth Search scene datetime is missing")
    except (
        requests.RequestException, ValueError, KeyError, TypeError, AttributeError
    ) as error:
        return {
            "mode": "live",
            "source": "Copernicus Sentinel-2 L2A · Earth Search C1",
            "source_status": "unavailable",
            "available_at": utcnow(),
            "observations": [],
            "errors": [{"stage": "search", "code": type(error).__name__}],
            "limitation": (
                "Источник Earth Search недоступен: поиск снимков не выполнен "
                "или вернул некорректный ответ. Наличие пригодных наблюдений "
                "не установлено."
            )
        }

    if scenes:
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
                    errors.append({
                        "stage": "scene",
                        "code": type(error).__name__,
                        "scene_id": scene.get("id")
                    })
                    continue

                if result is None:
                    continue

                observations.append(result)

                if len(observations) == 2:
                    break

    limitation = (
        "NDCI рассчитан для участка 100 × 100 м. "
        "Не подтверждает цветение или наличие токсинов."
    )

    if len(observations) == 0:
        if errors:
            empty_reason = "read_errors"
            limitation += " Поиск выполнен, но часть снимков не удалось прочитать."
        elif scenes:
            empty_reason = "filtered_out"
            limitation += (
                " Нет пригодных наблюдений за 45 дней: "
                "все найденные снимки отклонены фильтром воды и качества."
            )
        else:
            empty_reason = "no_scenes"
            limitation += " Поиск выполнен, снимков за 45 дней не найдено."

    elif len(observations) == 1:
        limitation += " Доступно только одно наблюдение."

    if errors:
        limitation += f" Ошибок чтения: {len(errors)}."

    return {
        "mode": "live",
        "source": "Copernicus Sentinel-2 L2A · Earth Search C1",
        "source_status": "degraded" if errors else "available",
        "available_at": utcnow(),
        "observations": observations,
        "limitation": limitation,
        "errors": errors,
        **({"empty_reason": empty_reason} if not observations else {})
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

    try:
        if isinstance(data, list):
            if args.historical:
                for index, point in enumerate(data):
                    try:
                        archive_time(point)
                    except ValueError as error:
                        raise ValueError(f"input[{index}]: {error}") from error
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

