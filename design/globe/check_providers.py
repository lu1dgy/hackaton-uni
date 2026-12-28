"""Check a real point against the configured AlgaDoc providers without changing the user's database."""
import argparse
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

import observations
from storage import Store


def check():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lat', type=float, default=32.82)
    parser.add_argument('--lon', type=float, default=35.59)
    parser.add_argument('--reservoir-id', default='kinneret')
    parser.add_argument('--require-risk', action='store_true')
    args = parser.parse_args()
    query = urlencode(dict(lat=args.lat, lon=args.lon, reservoir_id=args.reservoir_id))
    flags = observations.status()
    if args.require_risk and not flags['risk']:
        raise ValueError('No active risk provider. Check the risk, water and weather modules.')
    with tempfile.TemporaryDirectory(prefix='algadoc-check-') as folder:
        observations.STORE = Store(Path(folder))
        for kind in ('weather', 'water', 'history', 'risk'):
            if kind == 'risk' and not flags['risk']:
                print('Risk is disconnected. The atlas will show Unassessed.')
                continue
            code, block = observations.lookup(kind, query)
            if code != 200:
                raise ValueError(f'{kind} returned HTTP {code}. {block.get("error", "Invalid response")}')
            if kind == 'weather':
                print('Weather forecast rows', len(block['forecast']), block['available_at'])
            elif kind == 'water':
                samples = block['observations']
                usable = [o for o in samples if o['metric']=='ndci' and o['unit']=='1' and o['value'] is not None]
                print('NDCI samples', len(usable), 'of', len(samples), block['available_at'])
                if samples and not usable:
                    print('No usable unitless NDCI values for the atlas.')
            elif kind == 'history':
                times = [datetime.fromisoformat(o['observed_at']) for o in block['observations']]
                if times != sorted(times, reverse=True) or (samples and not times):
                    raise ValueError('History is missing observations or is out of order.')
                print('History rows', len(times))
            else:
                print('Risk', block['status'], 'valid until', block['valid_until'])
                print('Action', block['action_id'])
    print('Provider check passed.')


if __name__ == '__main__':
    try:
        check()
    except (ValueError, OSError, KeyError, TypeError) as err:
        sys.exit(f'Provider check failed. {err}')
