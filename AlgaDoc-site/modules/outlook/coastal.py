"""AlgaDoc marine surface observations, independent of lake models and thresholds."""
import datetime as dt
import json
import math
from pathlib import Path
import re
import threading
import time
from urllib.parse import parse_qs

from . import olci

CACHE_SECONDS = 6 * 60 * 60
SLOTS = threading.BoundedSemaphore(2)
STEP = 400 / 111320  # Approximately 400 m in latitude.


def coordinates(lat, lon):
    lat, lon = float(lat), float(lon)
    if not (-85 <= lat <= 85 and -180 <= lon <= 180):
        raise ValueError('Coordinates outside supported range')
    return lat, lon


def collect(lat, lon, *, start=None, end=None, limit=6, seconds=32):
    """Sample an inclusive UTC date range. Keep a single scene per day."""
    lat, lon = coordinates(lat, lon)
    now = dt.datetime.now(dt.timezone.utc)
    last = now.date() if end is None else dt.date.fromisoformat(end)
    first = last - dt.timedelta(days=13) if start is None else dt.date.fromisoformat(start)
    if not first <= last <= now.date() or type(limit) is not int or not 1 <= limit <= 50 or not 0 < seconds <= 600:
        raise ValueError('Invalid coastal observation window or budget')
    out = dict(lat=lat, lon=lon, start=str(first), end=str(last),
               checked_at=now.isoformat(timespec='seconds'), status='no_data',
               scenes_found=0, scenes_checked=0, rows=[])
    dx = STEP / math.cos(math.radians(lat))
    if abs(lon) + dx >= 180:
        return dict(out, reason='dateline')
    points = {'coast': [[(lon + i*dx, lat + j*STEP) for i in (-1, 0, 1) for j in (-1, 0, 1)]]}
    deadline = time.monotonic() + seconds
    try:
        items = olci.catalogue(lon, lat, str(first), str(last), limit, deadline=deadline)
        items = sorted(items, key=lambda item: item['properties']['datetime'], reverse=True)[:limit]
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        return dict(out, status='unavailable', reason='catalogue')
    out['scenes_found'] = len(items)
    if not items:
        return dict(out, reason='no_scenes')

    daily = {}
    reason = None
    for item in items:
        if time.monotonic() >= deadline:
            reason = 'time_limit'
            break
        try:
            if item['bbox'][2] - item['bbox'][0] > 85:
                reason = reason or 'dateline'
                continue
            result = olci.inspect_scene(item, points, deadline=deadline, marine_only=True)
            values = result['values'].get('coast')
            if values is not None:
                valid, total, _, _, chl, _, _, tsm = values
                date, scene = result['date'], result['scene']
                if not (first <= dt.date.fromisoformat(date) <= last
                        and re.fullmatch(r'[A-Za-z0-9_.-]{1,165}', scene)
                        and 3 <= valid <= total == 9 and math.isfinite(chl) and math.isfinite(tsm)
                        and min(chl, tsm) >= 0):
                    raise ValueError('Invalid marine sample')
                if date not in daily or daily[date]['valid'] < valid:
                    daily[date] = dict(date=date, scene=scene, valid=valid, total=total, chl=chl, tsm=tsm)
            out['scenes_checked'] += 1
        except (OSError, ValueError, KeyError, TypeError, IndexError, RuntimeError, ArithmeticError, AttributeError):
            reason = 'time_limit' if time.monotonic() >= deadline else 'scene_read'
    out['rows'] = [daily[d] for d in sorted(daily, reverse=True)]
    if reason:
        out['reason'] = reason
        if out['scenes_checked']:
            out['status'] = 'partial'
        elif reason != 'dateline':
            out['status'] = 'unavailable'
    elif daily:
        out['status'] = 'ok'
    else:
        out['reason'] = 'no_usable_pixels'
    return out


def lookup(query, root):
    """Public read-only lookup. Date and request budgets are fixed server-side."""
    try:
        q = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=2)
        if set(q) != {'lat', 'lon'} or any(not re.fullmatch(r'[-+]?[0-9]{1,3}(?:\.[0-9]{1,20})?', v[0])
                                           for v in q.values()):
            raise ValueError('Invalid coordinate pair')
        lat, lon = coordinates(q['lat'][0], q['lon'][0])
    except (ValueError, TypeError):
        return 400, dict(error='Use decimal latitude from −85 to 85 and longitude from −180 to 180.')

    # Use exact coordinates so adjacent searches never borrow observations.
    path = Path(root) / 'coastal' / f'{lat}_{lon}.json'
    try:
        if 0 <= time.time() - path.stat().st_mtime < CACHE_SECONDS:
            data = json.loads(path.read_bytes())
            if (data['lat'], data['lon']) == (lat, lon) and data['status'] in ('ok', 'no_data'):
                return 200, data
    except (OSError, ValueError, TypeError, KeyError):
        pass
    if not SLOTS.acquire(blocking=False):
        return 503, dict(status='unavailable', reason='busy', rows=[])
    try:
        data = collect(lat, lon)
        if data['status'] in ('ok', 'no_data'):
            try:
                olci.write(path, data)
            except OSError:
                pass  # A read-only cache must not prevent serving real observations.
        return (503 if data['status'] == 'unavailable' else 200), data
    finally:
        SLOTS.release()
