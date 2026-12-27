"""Fetch current integration examples, one weather forecast and up to two Sentinel-2 samples per site."""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import rasterio
import requests
from rasterio.warp import transform
from rasterio.windows import Window

STAC = 'https://earth-search.aws.element84.com/v1'
COLLECTION = 'sentinel-2-c1-l2a'


def utcnow():
    return datetime.now(UTC).isoformat(timespec='seconds').replace('+00:00', 'Z')


def sample(scene, lon, lat):
    # Require a contiguous water patch around the point, not just low scene cloud cover.
    assets = scene['assets']
    with rasterio.open(assets['scl']['href']) as scl:
        x, y = transform('EPSG:4326', scl.crs, [lon], [lat])
        r, c = scl.index(x[0], y[0])
        window = Window(c-3, r-3, 7, 7)
        mask = scl.read(1, window=window)
        if mask.shape != (7, 7) or not np.all(mask == 6):
            return None
        bounds = scl.window_bounds(Window(c-2, r-2, 5, 5))
        crs = scl.crs

    def band(name, factor):
        asset = assets[name]
        with rasterio.open(asset['href']) as src:
            if src.crs != crs:
                raise ValueError('Unexpected band CRS')
            win = src.window(*bounds).round_offsets().round_lengths()
            raw = src.read(1, window=win)
            if raw.shape != (5*factor, 5*factor):
                raise ValueError('Unexpected band resolution')
            info = asset['raster:bands'][0]
            values = raw.astype(float)*info['scale'] + info.get('offset', 0)
            values[(raw == info['nodata']) | (values <= 0)] = np.nan
            return values.reshape(5, factor, 5, factor).mean(axis=(1, 3))

    red, edge = band('red', 2), band('rededge1', 1)
    ndci = (edge-red)/(edge+red)
    count = int(np.isfinite(ndci).sum())
    if count < 20:
        return None
    return dict(observed_at=scene['properties']['datetime'], metric='ndci',
                value=round(float(np.nanmedian(ndci)), 5), unit='1',
                valid_pixels=count, total_pixels=25, scene_id=scene['id'],
                source=f"{STAC}/collections/{COLLECTION}/items/{scene['id']}")


def water(point):
    lon, lat = point['lon'], point['lat']
    observations, errors = [], []
    now = datetime.now(UTC)
    start = (now-timedelta(days=45)).strftime('%Y-%m-%dT%H:%M:%SZ')
    bbox = f"{max(-180,lon-.001):.6f},{max(-90,lat-.001):.6f},{min(180,lon+.001):.6f},{min(90,lat+.001):.6f}"
    try:
        response = requests.get(STAC+'/search', params=dict(collections=COLLECTION, bbox=bbox,
                                datetime=start+'/'+utcnow(), limit=50), timeout=20)
        response.raise_for_status()
        scenes = response.json()['features']
        scenes.sort(key=lambda item: item['properties']['datetime'], reverse=True)
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR', GDAL_HTTP_TIMEOUT='15',
                          GDAL_HTTP_CONNECTTIMEOUT='6', GDAL_HTTP_MAX_RETRY='1'):
            for scene in scenes:
                day = scene['properties']['datetime'][:10]
                if any(o['observed_at'][:10] == day for o in observations):
                    continue
                try:
                    result = sample(scene, lon, lat)
                except (rasterio.errors.RasterioError, ValueError, KeyError, OSError) as exc:
                    errors.append(type(exc).__name__)
                    continue
                if result:
                    observations.append(result)
                    if len(observations) == 2:
                        break
    except (requests.RequestException, ValueError, KeyError) as exc:
        errors.append(type(exc).__name__)
    note = ('NDCI, медиана на участке 100 × 100 м у точки. Не характеризует весь водоём и не подтверждает цветение.'
            if observations else 'За 45 дней не найден пригодный участок воды в доступных снимках.')
    if errors:
        note += f' Не удалось прочитать часть данных ({len(errors)}, {errors[0]}).'
    return dict(mode='live', source='Copernicus Sentinel-2 L2A · Earth Search C1',
                available_at=utcnow(), observations=observations, limitation=note)


def weather(point):
    """Fetch only the current Open-Meteo forecast, independent of any demo as_of."""
    fields = {"temperature_2m": "air_temp_c", "wind_speed_10m": "wind_m_s",
              "precipitation": "precip_mm", "shortwave_radiation": "shortwave_w_m2"}
    out = dict(mode="live", source="Open-Meteo", available_at=None, issued_at=None,
               forecast=[], observations=[], limitation="")
    try:
        hours = point.get("horizon_hours", 24)
        if type(hours) is not int or hours < 1:
            raise ValueError("horizon_hours должен быть положительным целым")
        params = dict(latitude=point["lat"], longitude=point["lon"], hourly=",".join(fields),
                      forecast_hours=hours + 2, wind_speed_unit="ms", timezone="GMT",
                      cell_selection="nearest")
        response = requests.get("https://api.open-meteo.com/v1/forecast", params=params,
                                headers={"Cache-Control": "no-cache"}, timeout=(5, 15))
        response.raise_for_status()
        data = response.json()
        now = datetime.now(UTC)
        out["available_at"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        if data["utc_offset_seconds"] != 0:
            raise ValueError("Часовой пояс источника отличается от UTC")
        hourly = data["hourly"]
        index = {stamp: i for i, stamp in enumerate(hourly["time"])}
        base = now.replace(minute=0, second=0, microsecond=0)
        rows = []
        for offset in range(1, hours + 1):
            stamp = (base + timedelta(hours=offset)).strftime("%Y-%m-%dT%H:%M")
            if stamp not in index:
                continue
            i = index[stamp]
            row = {"for_time": stamp + ":00Z"}
            for key, name in fields.items():
                series = hourly.get(key) or []
                row[name] = series[i] if i < len(series) else None
            rows.append(row)
        out["forecast"] = rows
        if len(rows) < hours:
            out["limitation"] = f"Получено {len(rows)} из {hours} часов прогноза."
        if any(None in row.values() for row in rows):
            out["limitation"] += " Часть значений отсутствует."
            out["limitation"] = out["limitation"].strip()
    except (requests.RequestException, KeyError, TypeError, ValueError, AttributeError) as exc:
        out["available_at"] = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        out["limitation"] = f"Прогноз Open-Meteo недоступен ({type(exc).__name__})."
    return out


def fetch(point):
    # This generates new live inputs; historical records are never backdated.
    if not (-90 <= point['lat'] <= 90 and -180 <= point['lon'] <= 180):
        raise ValueError('Expected WGS84 decimal degrees')
    if not point['reservoir_id'] or point['reservoir_id'] == 'demo-01':
        raise ValueError('Use a real site ID')
    w = water(point)
    met = weather(point)
    return dict(request={**point, 'as_of': utcnow()}, weather=met, water=w)


if __name__ == '__main__':
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name('requests.json')
    points = json.loads(path.read_text(encoding='utf-8'))
    if isinstance(points, dict):
        points = [points]
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(fetch, points))
    print(json.dumps(results, ensure_ascii=False, allow_nan=False, indent=2))
