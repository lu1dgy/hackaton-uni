"""AlgaDoc monthly NOAA CPC RONI. Refresh the packaged series with
python -m modules.outlook.enso_index. Offline evaluation never uses a live cache.
"""
import datetime as dt
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import tempfile
import threading
import time

import requests

SOURCE = 'https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/enso/roni/'
DATASET = 'ERSST.v6'
SEASONS = 'DJF JFM FMA MAM AMJ MJJ JJA JAS ASO SON OND NDJ'.split()
SNAPSHOT = Path(__file__).with_name('data') / 'AlgaDoc-roni.json'
CACHE = Path(tempfile.gettempdir()) / 'AlgaDoc-roni-v6.json'
LOCK = threading.Lock()
_retry_at = 0.0


def today():
    return dt.datetime.now(dt.timezone.utc).date()


def _validate(record, as_of):
    if (not isinstance(record, dict) or record.get('source') != SOURCE
            or record.get('dataset') != DATASET or not isinstance(record.get('values'), dict)
            or dt.date.fromisoformat(record['retrieved']) > as_of):
        raise ValueError('Invalid NOAA RONI metadata')
    values = record['values']
    # The central month and the following month must both have ended.
    stop = dt.date.fromisoformat(record['retrieved'])
    limit = (stop.year - 1950) * 12 + stop.month - 2
    if not (50 * 12 <= len(values) <= limit):
        raise ValueError('Incomplete archive or unfinished RONI season')
    for i, (key, value) in enumerate(values.items()):
        if (key != f'{1950+i//12}-{1+i%12:02}' or type(value) not in (int, float)
                or not -5 <= value <= 5):
            raise ValueError('Invalid or missing RONI month')
    return record


def parse(content, as_of):
    """Read the three-month means by centre month. Ignore retrospective episode colours."""
    html = content.decode('utf-8')
    headers = re.findall(r'<abbr\b[^>]*>\s*([A-Z]{3})\b', html)
    if (DATASET not in html or not headers or len(headers) % 12
            or headers != SEASONS * (len(headers) // 12)):
        raise ValueError('Unexpected NOAA RONI version or season order')
    values = {}
    for row in re.findall(r'<tr\b[^>]*>(.*?)</tr>', html, re.S | re.I):
        year = re.match(r'\s*<th\b[^>]*>\s*<p>\s*(\d{4})\s*</p>\s*</th>', row)
        if not year:
            continue
        cells = re.findall(r'<td\b[^>]*>(.*?)</td>', row, re.S | re.I)
        if not 1 <= len(cells) <= 12 or len(cells) != len(re.findall(r'<td\b', row, re.I)):
            raise ValueError('Invalid number of RONI seasons')
        for month, cell in enumerate(cells, 1):
            key = f'{year[1]}-{month:02}'
            text = re.sub('<[^>]+>', '', cell).strip().replace('−', '-')
            if key in values or not re.fullmatch(r'[+-]?\d\.\d+', text):
                raise ValueError('Duplicate or invalid RONI value')
            values[key] = float(text)
    return _validate(dict(source=SOURCE, provider='NOAA Climate Prediction Center',
                          dataset=DATASET, retrieved=as_of.isoformat(),
                          html_sha256=hashlib.sha256(content).hexdigest(),
                          units='degrees Celsius', values=values), as_of)


def fetch():
    start = time.monotonic()
    data = bytearray()
    with requests.get(SOURCE, timeout=(2, 4), stream=True, allow_redirects=False) as response:
        if response.status_code != 200:
            raise ValueError('NOAA RONI request failed')
        for chunk in response.iter_content(16384):
            data.extend(chunk)
            if len(data) > 512 * 1024 or time.monotonic() - start > 6:
                raise ValueError('NOAA RONI response exceeded limit')
    return parse(data, today())


def _save(path, record):
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as f:
        json.dump(record, f, indent=1, allow_nan=False)
        f.write('\n')
    Path(f.name).replace(path)


def _read(path):
    try:
        return _validate(json.loads(path.read_bytes()), today())
    except (OSError, ValueError, KeyError, TypeError):
        return None


@lru_cache(maxsize=1)
def _packaged():
    return _read(SNAPSHOT) or dict(source=SOURCE, dataset=DATASET, retrieved=None, values={})


def index(live=False):
    """Return the bundled snapshot or check NOAA at most once per UTC day on success."""
    global _retry_at
    base = _packaged()
    if not live:
        return base
    with LOCK:
        saved = _read(CACHE)
        if saved and len(saved['values']) >= len(base['values']) and saved['retrieved'] >= (base['retrieved'] or ''):
            base = saved
        if base['retrieved'] == today().isoformat() or time.monotonic() < _retry_at:
            return base
        try:
            fresh = fetch()
            if len(fresh['values']) < len(base['values']):
                raise ValueError('NOAA RONI archive regressed')
        except (requests.RequestException, ValueError, OSError):
            _retry_at = time.monotonic() + 900
            return base
        try:
            _save(CACHE, fresh)
        except OSError:
            _retry_at = time.monotonic() + 900
        return fresh


if __name__ == '__main__':
    data = fetch()
    if len(data['values']) < len(index()['values']):
        raise ValueError('Refusing to replace a more complete RONI snapshot')
    _save(SNAPSHOT, data)
    print('AlgaDoc NOAA RONI', data['retrieved'], len(data['values']), list(data['values'].items())[-3:])
