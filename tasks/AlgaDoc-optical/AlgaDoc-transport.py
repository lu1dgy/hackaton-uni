"""Single-reader Earth Search / HydroLAKES client with a crash-safe aggregate budget."""
import datetime as dt
import fcntl
import importlib
import json
from pathlib import Path
import re
import sys
import urllib.parse

import requests

sys.dont_write_bytecode = True
op = importlib.import_module('AlgaDoc-optical')
CACHE, check, save = op.CACHE, op.check, op.save
LEDGER = CACHE/'AlgaDoc-transfer.json'
LIMIT = 665_000_000  # Decimal MB, leave headroom for transport and aborted connections
S3 = 'e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com'


class Limit(Exception):
    pass


class Network:
    def __init__(self, allowance=LIMIT):
        CACHE.mkdir(exist_ok=True, parents=True)
        self.lock = (CACHE/'AlgaDoc-worker.lock').open('a')
        fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.http = requests.Session()
        self.http.headers.update({'Accept-Encoding': 'identity', 'User-Agent': 'AlgaDoc-optical/1.0'})
        self.stats = json.loads(LEDGER.read_bytes()) if LEDGER.exists() else dict(charged=0, received=0, requests=0)
        self.cap = min(LIMIT, self.stats['charged']+int(allowance))

    def close(self):
        self.http.close()
        self.lock.close()

    def fetch(self, url, params=None, start=None, size=2_000_000, version=None):
        if (CACHE/'AlgaDoc-pause').exists():
            raise Limit('paused')
        u = urllib.parse.urlsplit(url)
        headers = {}
        if start is None:
            check(url in (op.spatial.S2, op.spatial.HYDRO), 'unknown_api')
        else:
            check(u.scheme == 'https' and u.netloc == S3 and u.path.endswith('.tif')
                  and not u.query and not u.fragment, 'unknown_asset')
            headers['Range'] = f'bytes={start}-{start+size-1}'
            if version:
                headers['If-Match'] = version
        stats = self.stats
        extra = 8192
        if size <= 0 or stats['charged']+size+extra > self.cap:
            raise Limit('traffic_limit')
        # Reserve even if a process dies in the middle of a request.
        stats['charged'] += size+extra
        stats['requests'] += 1
        save(LEDGER, stats)
        with self.http.get(url, params=params, stream=True, headers=headers,
                           timeout=(8, 35), allow_redirects=False) as res:
            res.raise_for_status()
            check(res.headers.get('Content-Encoding', 'identity') == 'identity', 'encoded_response')
            length = int(res.headers.get('Content-Length', size))
            check(length <= size, 'oversized_response')
            total, tag = None, res.headers.get('ETag')
            if start is not None:
                check(res.status_code == 206, 'range_not_honoured')
                m = re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)', res.headers.get('Content-Range', ''))
                check(m and int(m[1]) == start and int(m[2]) == start+size-1, 'bad_content_range')
                total = int(m[3])
                check(tag and (not version or tag == version), 'asset_version_changed')
            else:
                check(res.status_code == 200, 'api_status')
            data = res.raw.read(length, decode_content=False)
            stats['received'] += len(data)
            stats['charged'] -= size-len(data)
            save(LEDGER, stats)
            check(start is None or len(data) == size, 'truncated_range')
            return data, total, tag

    def metadata(self, url, params, size=2_000_000):
        name = op.digest(op.pack([url, params]))
        p = CACHE/'api'/f'AlgaDoc-{name}.json'
        if p.exists():
            return json.loads(p.read_bytes())
        b = self.fetch(url, params=params, size=size)[0]
        data = json.loads(b)
        check('error' not in data and 'features' in data, 'api_response')
        op.atomic(p, b)
        return data

    def polygon(self, i):
        params = dict(f='json', outSR=4326, geometryPrecision=5,
                      outFields='Hylak_id,Lake_name,Country,Lake_area,Depth_avg',
                      returnGeometry='true', where=f'Hylak_id={int(i)}')
        a = self.metadata(op.spatial.HYDRO, params, 8_000_000)['features']
        check(len(a) == 1 and a[0]['attributes']['Hylak_id'] == i, 'no_unique_polygon')
        return a[0]

    def search(self, g, lo, hi, limit=60):
        params = dict(collections='sentinel-2-c1-l2a', bbox=','.join(map(str,g['bounds'])),
                      limit=limit, datetime=f'{lo}T00:00:00Z/{hi}T23:59:59Z')
        return self.metadata(op.spatial.S2, params, 4_000_000)

    def block(self, asset, start, size, tag=None):
        url = asset['href']
        key = op.digest(op.pack([url, asset['file:checksum'], start, size]))
        path = CACHE/'ranges'/f'AlgaDoc-{key}.bin'
        if path.exists():
            line, b = path.read_bytes().split(b'\n', 1)
            saved, sha = json.loads(line)
            check(len(b) == size and op.digest(b) == sha and (not tag or tag == saved), 'cached_block')
            return b, saved
        b, n, saved = self.fetch(url, start=start, size=size, version=tag)
        check(n == asset['file:size'], 'asset_size_changed')
        op.atomic(path, op.pack([saved, op.digest(b)])+b'\n'+b)
        return b, saved


import os
import struct
from collections import defaultdict
import numpy as np
import rasterio as rio
from rasterio import warp


def directories(b):
    """Read only classic little-endian TIFF tile directories. GDAL decodes the pixels."""
    check(b[:4] == b'II*\x00', 'unsupported_tiff')
    result = []
    start = struct.unpack_from('<I', b, 4)[0]
    while start:
        check(len(result) < 16, 'invalid_tiff_directory_chain')
        count = struct.unpack_from('<H', b, start)[0]
        tags = {}
        for j in range(count):
            key, kind, n, ptr = struct.unpack_from('<HHII', b, start+2+j*12)
            if key in (256, 257, 322, 323):
                check(n == 1 and kind in (3,4), 'bad_shape')
                tags[key] = ptr
            if key in (324, 325):
                check(kind in (3,4) and 0 < n < 10000, 'bad_tile_offsets')
                size = 2 if kind == 3 else 4
                pos = start+10+j*12 if size*n <= 4 else ptr
                tags[key] = struct.unpack_from('<'+('H' if kind == 3 else 'I')*n, b, pos)
        result.append(tags)
        start = struct.unpack_from('<I', b, start+2+count*12)[0]
    return result


def coalesce(ranges):
    current = None
    for start, end in sorted(ranges):
        if current is not None and start-current[1] <= 64 and end-current[0] <= 4_000_000:
            current[1] = max(end, current[1])
        else:
            if current is not None:
                yield current
            current = [start, end]
    if current is not None:
        yield current


def samples(net, item, key, g, subset, target):
    asset = item['assets'][key]
    check('/'+item['id']+'/' in asset['href'], 'wrong_scene_asset')
    raw, tag = net.block(asset, 0, 8192)
    dirs = directories(raw)
    native = dirs[0]
    check([native[257], native[256]] == asset['proj:shape'], 'stac_shape')
    check(asset['gsd'] == (20 if key in ('scl','rededge1') else 10), 'unexpected_resolution')
    level = max(j for j,d in enumerate(dirs) if asset['gsd']*native[256]/d[256] <= target+.05)
    d = dirs[level]
    w, h, bw, bh = d[256], d[257], d[322], d[323]
    check(0 < bw <= 2048 and 0 < bh <= 2048, 'invalid_block_size')
    epsg = item['properties']['proj:epsg']
    tr = rio.Affine(*asset['proj:transform'][:6])*rio.Affine.scale(native[256]/w, native[257]/h)
    check(abs(tr.a-target) < .5 and abs(tr.e+target) < .5, 'no_matching_overview')
    x, y = warp.transform('EPSG:4326', f'EPSG:{epsg}', g['xs'], g['ys'])
    col, row = (~tr)*(np.asarray(x), np.asarray(y))
    ok = subset & (col >= 0) & (row >= 0) & (col < w) & (row < h)
    col, row = np.floor(col).astype(int), np.floor(row).astype(int)
    tiles = ((w+bw-1)//bw)*(row//bh)+col//bw
    used = np.unique(tiles[ok])
    out = np.full(len(ok), np.nan)
    ranges = []
    for j in used:
        offset, n = d[324][j], d[325][j]
        if offset == n == 0:
            continue
        check(offset > 0 and n > 0 and offset+n <= asset['file:size'], 'bad_block')
        ranges.append((offset, offset+n))
    # Reconstruct a sparse local TIFF only for requested blocks. No implicit GDAL HTTP calls.
    p = CACHE/f'AlgaDoc-band-{os.getpid()}.tif'
    try:
        with p.open('wb') as f:
            f.write(raw)
            f.truncate(asset['file:size'])
            for start, end in coalesce(ranges):
                b, _ = net.block(asset, start, end-start, tag)
                f.seek(start)
                f.write(b)
        opts = {'overview_level':level-1} if level else {}
        with rio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR', GDAL_PAM_ENABLED='NO',
                     GDAL_NUM_THREADS='1'), rio.open(p, **opts) as ds:
            check(ds.shape == (h,w) and ds.block_shapes == [(bh,bw)] and ds.count == 1, 'cog_grid')
            check(ds.crs.to_epsg() == epsg and ds.transform.almost_equals(tr), 'cog_transform')
            check(ds.nodata == 0, 'cog_nodata')
            for j in used:
                mask = ok & (tiles == j)
                first = np.flatnonzero(mask)[0]
                box = ds.block_window(1, int(row[first]//bh), int(col[first]//bw))
                a = ds.read(1, window=box)
                out[mask] = a[row[mask] % bh, col[mask] % bw]
    finally:
        p.unlink(missing_ok=True)
    if key != 'scl':
        band = asset['raster:bands'][0]
        check(band['nodata'] == 0 and 0 < band['scale'] <= .001, 'reflectance_scale')
        out[out == 0] = np.nan
        out = out*band['scale'] + band.get('offset', 0)
    return out


def resolution(g):
    west, south, east, north = g['bounds']
    h, w = g['mask'].shape
    spacing = 111320*min((north-south)/h, (east-west)/w*np.cos(np.deg2rad((north+south)/2)))
    return max([20]+[s for s in (40,80,160) if s <= spacing])


def tile(net, item, g, subset):
    res = resolution(g)
    # Use the native 20 m Scene Classification Layer even for coarser reflectance.
    water = samples(net, item, 'scl', g, subset, 20) == 6
    blank = np.full(len(water), np.nan)
    if not water.any():
        return blank, blank
    red, edge, green = [samples(net, item, k, g, water, res) for k in ('red','rededge1','green')]
    v = water & (red>0) & (edge>0) & (green>0) & (np.maximum.reduce([red,edge,green]) < .4)
    return np.where(v, (edge-red)/np.maximum(.0001, edge+red), np.nan), np.where(
        v, (red-green)/np.maximum(.0001, red+green), np.nan)
