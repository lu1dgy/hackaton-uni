"""Lake surface observations for descriptive follow-up of reported river events."""
import argparse
import datetime as dt
import json
from pathlib import Path
import zipfile

DATA = Path(__file__).resolve().parent / 'data'
ASSETS = DATA.parents[2] / 'design/globe/assets'
OUTPUT = ASSETS / 'AlgaDoc-transit-observations.json'


def build(issued, catalogue):
    # Preserve the date, pixel counts and daily mean used in updated.olci_comparison.
    # No other product can fill a missing OLCI day. Full scenes stay in measurements.
    lakes = {}
    latest = (dt.date.fromisoformat(issued) - dt.timedelta(days=3)).isoformat()
    with zipfile.ZipFile(DATA / 'AlgaDoc-measurements.zip') as archive:
        for key in sorted(catalogue, key=int):
            filename = 'olci/' + str(key)
            if filename not in archive.NameToInfo:
                continue
            best = {}
            for date, n, total, value, *_ in json.loads(archive.read(filename)):
                if not '2023-01-01' <= date <= latest:
                    continue
                if not (max(3, .25 * total) <= n <= total and .01 <= value <= 300):
                    continue
                if date not in best or best[date][1] < n:
                    best[date] = [date, n, total, value]
            if best:
                lakes[str(key)] = [best[d] for d in sorted(best)]
    return dict(issued=issued, through=latest, product='Sentinel-3 OLCI CHL_NN',
                credit='Contains modified Copernicus Sentinel-3 data',
                columns=['date', 'valid', 'total', 'mean_mg_m3'], lakes=lakes)


def save(issued, catalogue, check=False):
    data = build(issued, catalogue)
    if check:
        if json.loads(OUTPUT.read_bytes()) != data:
            raise ValueError('Refresh AlgaDoc with python3 -m modules.outlook.transit_observations')
    else:
        OUTPUT.write_text(json.dumps(data, separators=(',', ':'), allow_nan=False),encoding='utf-8')
    count = sum(map(len, data['lakes'].values()))
    print(len(data['lakes']), 'lakes with OLCI data,', count, 'screened dates through', data['through'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    atlas = json.loads((ASSETS / 'AlgaDoc-outlook.json').read_bytes())
    save(atlas['issued'], atlas['catalogue'], parser.parse_args().check)
