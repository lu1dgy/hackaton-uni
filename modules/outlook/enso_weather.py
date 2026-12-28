"""AlgaDoc historical weather by lagged RONI band. Never a forecast input.

Match the calendar month of the target week's midpoint. For each historical
target year, count back to the corresponding issue month and then five more
months to the RONI centre. Each year contributes at most one pair of monthly
means. Seven days of precipitation means seven times the monthly daily rate.

Rebuild with python -m modules.outlook.enso_weather (numcodecs at build time).
The NASA POWER grid is shared by all catalogue locations in the same cell.
"""
import datetime as dt
from functools import lru_cache
import gzip
import json
from pathlib import Path

DATA = Path(__file__).with_name('data')
FILE = DATA / 'AlgaDoc-enso-weather.json.gz'
CATALOGUE = DATA.parents[2] / 'design/globe/assets/AlgaDoc-outlook.json'
ROOT = ('https://nasa-power.s3.us-west-2.amazonaws.com/merra2/temporal/'
        'power_merra2_monthly_temporal_utc.zarr/')
FIRST, LAST, LAG, MIN_YEARS = 1981, 2025, 5, 3


@lru_cache(maxsize=1)
def _data():
    try:
        with gzip.open(FILE, 'rt') as stream:
            data = json.load(stream)
        if (data['schema'] == 'AlgaDoc-enso-weather/1'
                and (data['start_year'], data['end_year'], data['lag_months']) == (FIRST, LAST, LAG)):
            return data
    except (OSError, EOFError, ValueError, KeyError):
        pass
    return None


def context(i, date, lead):
    """Describe the historical contrast for a local atmospheric grid cell."""
    issue = dt.date.fromisoformat(str(date))
    if lead not in (14, 30) or issue.year <= LAST:
        return None
    data = _data()
    key = data and data['locations'].get(str(i))
    if key is None:
        return None
    target = issue + dt.timedelta(days=lead + 3)
    offset = (target.month - issue.month) % 12
    period = (target.month - 1) * 3 + offset
    row = [column[period][key] for column in data['columns']]
    grid = data['cells'][key]
    bands = {}
    for j, name in enumerate(('warm', 'neutral', 'cold')):
        count, temp, rain = row[3*j:3*j + 3]
        bands[name] = dict(years=count,
                           air_c=round(temp / (100 * count), 2) if count >= MIN_YEARS else None,
                           rain_mm=round(7 * rain / (100 * count), 2) if count >= MIN_YEARS else None)
    w, a, p, n, b, q = row[:6]
    enough = min(w, n) >= MIN_YEARS
    return dict(source='NASA POWER', resolution='month', grid=grid,
                start_year=FIRST, end_year=LAST, target_month=target.month,
                warm_years=w, neutral_years=n, bands=bands,
                air_delta_c=round((a / w - b / n) / 100, 2) if enough else None,
                rain_delta_mm=round(7 * (p / w - q / n) / 100, 2) if enough else None)


def _band_values(values, month, offset):
    # Include the actual previous calendar year at the January boundary.
    result = []
    for year in range(FIRST, LAST + 1):
        y, m = divmod(year * 12 + month - 1 - offset - LAG, 12)
        result.append(values[f'{y:04}-{m + 1:02}'])
    return result


def _totals(series, roni):
    """Store paired counts and sums in source hundredths to defer rounding."""
    import numpy as np
    roni = np.asarray(roni)
    valid = np.isfinite(series).all(axis=2)
    rows = []
    for group in (roni >= .5, abs(roni) < .5, roni <= -.5):
        include = valid & group[:, None]
        n = include.sum(axis=0)
        total = np.where(include[:, :, None], series, 0).sum(axis=0)
        rows.append(np.column_stack((n, np.rint(100 * total))))
    return np.hstack(rows).astype(int).T.tolist()


def _cell(lat, lon):
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError('Invalid POWER coordinates')
    return int((lat + 90) * 2 + .5), int((lon + 180) / .625 + .5) % 576


def _power(cells, cache):
    """Read only NASA POWER monthly tiles with one or more catalogue entries."""
    from collections import defaultdict
    from concurrent.futures import ThreadPoolExecutor
    import numpy as np
    from numcodecs import get_codec
    import requests

    def read(key):
        path = cache / key
        if not path.exists():
            response = requests.get(ROOT + key, timeout=(6, 30))
            response.raise_for_status()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(response.content)
        return path.read_bytes()

    meta = json.loads(read('.zmetadata'))['metadata']

    def decode(name, key):
        spec = meta[name + '/.zarray']
        raw = get_codec(spec['compressor']).decode(read(name + '/' + key))
        a = np.frombuffer(raw, dtype=spec['dtype'])
        for filt in reversed(spec['filters'] or []):
            a = get_codec(filt).decode(a)
        return a.reshape(spec['chunks'], order=spec['order'])

    lat = decode('lat', '0')
    lon = decode('lon', '0')
    months = (LAST - FIRST + 1) * 12
    time = decode('time', '0')
    dates = np.datetime64('1981-01-31') + time[:months].astype('timedelta64[D]')
    if (meta['time/.zattrs']['units'] != 'days since 1981-01-31 00:00:00'
            or not np.array_equal(dates.astype('datetime64[M]'), np.datetime64('1981-01') + np.arange(months))
            or not np.allclose(lat, np.arange(361) / 2 - 90, atol=1e-9, rtol=0)
            or not np.allclose(lon, np.arange(576) * .625 - 180, atol=1e-9, rtol=0)):
        raise ValueError('NASA POWER spatial grid or time index changed')
    variables = ('T2M', 'PRECTOTCORR')
    for name, unit in zip(variables, ('C', 'mm/day')):
        attrs = meta[name + '/.zattrs']
        if (attrs['units'] != unit or attrs['cell_methods'] != 'time: mean'
                or attrs['_ARRAY_DIMENSIONS'] != ['time', 'lat', 'lon']
                or meta[name + '/.zarray']['chunks'] != [len(time), 30, 30]):
            raise ValueError('NASA POWER monthly format changed')
    tiles = defaultdict(list)
    for pos, (y, x) in enumerate(cells):
        tiles[y // 30, x // 30].append((pos, y % 30, x % 30))
    out = np.empty((months, len(cells), 2), dtype=float)

    def collect(tile):
        y, x = tile
        ids, iy, ix = zip(*tiles[tile])
        for j, name in enumerate(variables):
            field = decode(name, f'0.{y}.{x}')[:months, iy, ix].astype(float).round(2)
            attrs = meta[name + '/.zattrs']
            field[(field < attrs['valid_min']) | (field > attrs['valid_max'])] = np.nan
            out[:, ids, j] = field

    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(collect, tiles))
    return out


def build(cache):
    import hashlib
    from .enso_index import index
    roni = index()
    catalogue = json.loads(CATALOGUE.read_bytes())['catalogue']
    points = {key: _cell(*row[2:4]) for key, row in catalogue.items()}
    cells = sorted(set(points.values()))
    ids = {cell: i for i, cell in enumerate(cells)}
    locations = {key: ids[cell] for key, cell in points.items()}
    series = _power(cells, cache)
    # Group corresponding quantities for all cells to keep the offline file small.
    columns = [[] for _ in range(9)]
    for month in range(1, 13):
        for offset in range(3):
            values = _band_values(roni['values'], month, offset)
            for column, totals in zip(columns, _totals(series[month-1::12], values)):
                column.append(totals)
    summary = dict(schema='AlgaDoc-enso-weather/1', source='NASA POWER MERRA-2 monthly UTC',
                   url=ROOT, reference='https://registry.opendata.aws/nasa-power/',
                   variables=['T2M', 'PRECTOTCORR'], roni_source=roni['source'],
                   roni_html_sha256=roni['html_sha256'], lag_months=LAG,
                   start_year=FIRST, end_year=LAST, locations=locations, columns=columns,
                   cells=[[y / 2 - 90, x * .625 - 180] for y, x in cells],
                   series_sha256=hashlib.sha256(series.astype('<f8').tobytes()).hexdigest())
    payload = json.dumps(summary, separators=(',', ':'), allow_nan=False).encode()
    FILE.write_bytes(gzip.compress(payload, mtime=0))
    _data.cache_clear()
    print('AlgaDoc NASA POWER', len(locations), 'locations in', len(cells), 'cells')


if __name__ == '__main__':
    import argparse
    import tempfile
    parser = argparse.ArgumentParser()
    parser.add_argument('--cache', type=Path, help='Directory for monthly NASA POWER tiles')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        build(args.cache or Path(tmp))
