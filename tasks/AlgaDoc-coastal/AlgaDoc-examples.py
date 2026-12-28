"""Build the AlgaDoc offline archive with the same marine filter as live lookups.

Run with the atlas Python environment from the repository root:
    python3 -B tasks/AlgaDoc-coastal/AlgaDoc-examples.py
    python3 -B tasks/AlgaDoc-coastal/AlgaDoc-examples.py --check
"""
import argparse
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUTPUT = ROOT / 'design/globe/assets/AlgaDoc-coastal.json'
START, END = '2026-12-14', '2026-12-27'
LIMIT = 24
SOURCE = 'https://planetarycomputer.microsoft.com/dataset/sentinel-3-olci-wfr-l2-netcdf'

# Fixed centers in open water, in WGS84 latitude, longitude order.
# City names locate the area. No intake, pier or sampling station is implied.
SITES = [
    ('tel-aviv', 'Tel Aviv', 'Mediterranean Sea', 32.075, 34.735),
    ('barcelona', 'Barcelona', 'Mediterranean Sea', 41.389, 2.231),
    ('san-diego', 'San Diego', 'North Pacific Ocean', 32.88, -117.285),
    ('lima', 'Lima', 'South Pacific Ocean', -12.155, -77.064),
    ('cape-town', 'Cape Town', 'South Atlantic Ocean', -33.92, 18.33),
    ('sydney', 'Sydney', 'Tasman Sea', -33.89, 151.325),
    ('perth', 'Perth', 'Indian Ocean', -31.99, 115.715),
    ('recife', 'Recife', 'South Atlantic Ocean', -8.121, -34.846),
    ('jeddah', 'Jeddah', 'Red Sea', 21.61, 39.046),
]


def fetch(site):
    from modules.outlook.coastal import collect

    key, name, sea, lat, lon = site
    data = collect(lat, lon, start=START, end=END, limit=LIMIT, seconds=180)
    print(key, data['status'], data.get('reason', ''), len(data['rows']), 'days,',
          data['scenes_checked'], 'of', data['scenes_found'], 'scenes checked', flush=True)
    return dict(id=key, name=name, sea=sea, **data)


def validate(archive):
    if archive['source'] != SOURCE or len(archive['sites']) != len(SITES):
        raise ValueError('Unexpected archive source or site count')
    for site, expected in zip(archive['sites'], SITES):
        if tuple(site[k] for k in ('id', 'name', 'sea', 'lat', 'lon')) != expected:
            raise ValueError(f'Unexpected site for {expected[0]}')
        if (site['start'], site['end']) != (START, END):
            raise ValueError(f'Unexpected date window for {expected[0]}')
        if datetime.fromisoformat(site['checked_at']).tzinfo is None:
            raise ValueError(f'Missing time zone for {expected[0]}')
        rows = site['rows']
        status = 'ok' if rows else 'no_data'
        # Preserve the previous release on source failures. A completed search
        # with no suitable observations is still a valid archive entry.
        if (site['status'] != status or site['scenes_checked'] != site['scenes_found']
                or not len(rows) <= site['scenes_checked'] < LIMIT):
            raise ValueError(f'Incomplete source check for {expected[0]}')
        dates = [r['date'] for r in rows]
        if dates != sorted(set(dates), reverse=True):
            raise ValueError(f'Expected one row per date for {expected[0]}')
        for row in rows:
            day = date.fromisoformat(row['date'])
            if not START <= str(day) <= END or day.strftime('%Y%m%d') not in row['scene']:
                raise ValueError(f'Inconsistent scene date for {expected[0]}')
            if not 3 <= row['valid'] <= row['total'] == 9:
                raise ValueError(f'Unexpected sampling coverage for {expected[0]}')
            if any(not math.isfinite(row[k]) or row[k] < 0 for k in ('chl', 'tsm')):
                raise ValueError(f'Invalid concentration for {expected[0]}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Validate the saved file offline')
    args = parser.parse_args()
    if args.check:
        archive = json.loads(OUTPUT.read_bytes())
    else:
        with ProcessPoolExecutor(max_workers=3) as pool:
            sites = list(pool.map(fetch, SITES))
        for index, site in enumerate(sites):
            if site['status'] in ('unavailable', 'partial'):
                sites[index] = fetch(SITES[index])
        archive = dict(source=SOURCE, sites=sites)
    validate(archive)
    if not args.check:
        OUTPUT.write_text(json.dumps(archive, separators=(',', ':'), allow_nan=False) + '\n')
    days = sum(len(s['rows']) for s in archive['sites'])
    print(f'AlgaDoc coastal archive · {len(SITES)} sites · {days} site-days · {START} to {END}')


if __name__ == '__main__':
    main()
