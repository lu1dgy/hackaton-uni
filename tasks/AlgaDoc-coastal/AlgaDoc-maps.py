"""Download the north-up archival basemaps for the AlgaDoc coastal examples.

Run with the atlas Python environment. Pass --check to verify local files offline.
Sentinel-2 cloudless by EOX IT Services GmbH, https://maps.eox.at/
Contains modified Copernicus Sentinel data 2016, CC BY 4.0.
These are backgrounds only. The OLCI samples are collected independently.
"""
import argparse
import math
import runpy
import warnings
from pathlib import Path

import numpy as np
import requests
from rasterio.errors import NotGeoreferencedWarning
from rasterio.io import MemoryFile

HERE = Path(__file__).resolve().parent
SITES = runpy.run_path(str(HERE / 'AlgaDoc-examples.py'))['SITES']
OUT = HERE.parents[1] / 'design/globe/assets/coastal'
URL = 'https://tiles.maps.eox.at/wms'
METRES_PER_PIXEL = 12.5


def fetch(lat, lon, width):
    # Keep all frames at the native scale used in AlgaDoc-coastal-map.js.
    dx = width * METRES_PER_PIXEL / (2 * 111320 * math.cos(math.radians(lat)))
    dy = width * METRES_PER_PIXEL / (4 * 111320)
    if abs(lat) + dy >= 90 or abs(lon) + dx >= 180:
        raise ValueError('Static map needs split bounds')
    bbox = ','.join(f'{n:.10f}' for n in (lon - dx, lat - dy, lon + dx, lat + dy))
    response = requests.get(URL, params=dict(
        service='WMS', request='GetMap', version='1.1.1', layers='s2cloudless',
        styles='', srs='EPSG:4326', bbox=bbox, width=width, height=width // 2,
        format='image/jpeg'), timeout=(6, 30))
    response.raise_for_status()
    return response.content


def check(data, key, width):
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore', category=NotGeoreferencedWarning)
        with MemoryFile(data) as src, src.open() as image:
            if (image.driver, image.width, image.height, image.count) != ('JPEG', width, width // 2, 3):
                raise ValueError(f'{key} basemap has unexpected format or dimensions')
            rgb = image.read().astype(int).transpose(1, 2, 0)
    # A missing EOX mosaic can be a valid JPEG of a white mask on navy.
    blank = (rgb >= 250).all(axis=2) | (abs(rgb - [24, 44, 77]) <= 3).all(axis=2)
    if blank.mean() > 0.97 or rgb.std(axis=(0, 1)).max() < 2:
        raise ValueError(f'{key} basemap appears to be empty')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    images = {}
    for key, _, _, lat, lon in SITES:
        path = OUT / f'{key}.jpg'
        # A wider context is needed to show the coast off Jeddah.
        width = 1440 if key == 'jeddah' else 960
        data = path.read_bytes() if args.check else fetch(lat, lon, width)
        check(data, key, width)
        print(key, lat, lon, len(data), 'bytes', flush=True)
        images[path] = data
    if not args.check:
        OUT.mkdir(parents=True, exist_ok=True)
        for path, data in images.items():
            path.write_bytes(data)


if __name__ == '__main__':
    main()
