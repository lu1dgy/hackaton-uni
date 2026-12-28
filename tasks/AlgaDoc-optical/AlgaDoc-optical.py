"""AlgaDoc. Offline, as-of Sentinel-2 polygon history. Never touches the source cache."""
import argparse
import calendar
import collections
import datetime as dt
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import warnings

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
RAW = Path.home()/'.cache/algadoc/research'
CACHE = Path.home()/'.cache/algadoc/parallel/AlgaDoc-optical'
DEST = HERE/'AlgaDoc-optical-history.json.gz'
sys.path.append(str(RAW/'deps'))
import numpy as np
from rasterio import warp
from modules.outlook import spatial

DAY = dt.date.fromisoformat
SCENE = re.compile(r'S2[ABCD]_T(\d\d)([C-HJ-NP-X])([A-HJ-NP-Z])([A-HJ-NP-V])_(\d{8}T\d{6})_L2A')
THRESHOLD = 0.05
MIN_N, MIN_AREA = 20, 0.10
SPAN, WINDOW = 45, 30


def pack(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def atomic(path, content):
    CACHE.mkdir(exist_ok=True, parents=True)
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = CACHE/f'AlgaDoc-{path.name}.{os.getpid()}.part'
    try:
        tmp.write_bytes(content)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def save(path, obj):
    b = pack(obj)
    atomic(path, gzip.compress(b, mtime=0) if path.suffix == '.gz' else b)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def check(ok, why):
    if not ok:
        raise ValueError(why)


def geometry(i, feature):
    a, rings = feature['attributes'], feature['geometry']['rings']
    check(a['Hylak_id'] == i and i > 0, 'geometry_id')
    check(math.isfinite(a['Lake_area']) and a['Lake_area'] > 0, 'area')
    check(rings and all(len(r) >= 4 and r[0] == r[-1] for r in rings), 'unclosed_ring')
    pts = np.array([p[:2] for ring in rings for p in ring], dtype=float)
    check(np.all(np.abs(pts) <= (180, 90)), 'invalid_lonlat')
    check(np.all(np.ptp(pts, axis=0) > 0), 'empty_bounds')
    g = spatial.grid(feature)
    west, south, east, north = g['bounds']
    cell_area = ((east-west)*(north-south)*111.32**2/g['mask'].size)
    ratio = float(cell_area*np.cos(np.deg2rad(g['ys'])).sum()/g['area'])
    check(0.8 <= ratio <= 1.2, 'rasterized_area_mismatch')
    key = digest(pack([i, g['area'], rings]))
    grid_id = digest(pack([key, g['mask'].shape, g['bounds']]) +
                     g['mask'].tobytes() + np.round([g['xs'], g['ys']], 11).astype('<f8').tobytes())
    g.update(id=i, grid_id=grid_id, tiles={})
    desc = dict(name=(a.get('Lake_name') or '').strip(), country=a.get('Country'),
                area_km2=g['area'], bounds=g['bounds'], grid=list(g['mask'].shape),
                cells=len(g['xs']), geometry_sha256=key, grid_sha256=grid_id,
                raster_to_polygon_area=round(ratio, 5))
    return g, desc


def footprint(g, m):
    """Check that reported MGRS tiles can actually contain the valid pixels."""
    tile = m.group(1, 2, 3, 4)
    if tile in g['tiles']:
        return g['tiles'][tile]
    zone, band, col, row = tile
    zone = int(zone)
    check(1 <= zone <= 60, 'mgrs_zone')
    letters = ('ABCDEFGH', 'JKLMNPQR', 'STUVWXYZ')[(zone-1) % 3]
    check(col in letters, 'mgrs_column')
    x0 = 100000*(1 + letters.index(col))
    y0 = 100000*(('ABCDEFGHJKLMNPQRSTUV'.index(row)-(0 if zone % 2 else 5)) % 20)
    south = -80 + 8*'CDEFGHJKLMNPQRSTUVWX'.index(band)
    north = 84 if band == 'X' else south+8
    check(south-2 < g['bounds'][3] and north+2 > g['bounds'][1], 'mgrs_latitude')
    epsg = (32600 if band >= 'N' else 32700)+zone
    x, y = warp.transform('EPSG:4326', f'EPSG:{epsg}', g['xs'], g['ys'])
    # Nominal 100 km MGRS square with Sentinel's ~10 km overlap and rounding.
    sel = (np.abs(np.asarray(x)-x0-50000) <= 62000) & (
        np.abs((np.asarray(y)-y0-50000+1000000) % 2000000-1000000) <= 62000)
    check(sel.any(), 'tile_does_not_intersect_polygon')
    g['tiles'][tile] = sel
    return sel


def validate(g, frame, cutoff, grid_id=None):
    d, x, b, c, scenes = frame
    day = DAY(d)
    check(day.isoformat() == d and DAY('2015-06-23') <= day <= cutoff, 'date_outside_cutoff')
    if grid_id is not None:
        check(grid_id == g['grid_id'], 'grid_fingerprint')
    x, b = np.asarray(x, dtype=float), np.asarray(b, dtype=float)
    check(x.shape == b.shape == g['weights'].shape, 'grid_size')
    valid = np.isfinite(x)
    check(not (np.isinf(x).any() or np.isinf(b).any()), 'infinite_value')
    check(np.array_equal(valid, np.isfinite(b)), 'aux_mask')
    check(np.all(np.abs(x[valid]) < 1) and np.all(np.abs(b[valid]) < 1), 'invalid_ratio')
    check(valid.sum() >= MIN_N, 'few_cells')
    area = float(g['weights'][valid].sum())
    check(area >= MIN_AREA, 'low_area')
    check(math.isclose(area, float(c), rel_tol=0, abs_tol=1.e-8), 'coverage_mismatch')
    check(isinstance(scenes, list) and scenes and len(set(scenes)) == len(scenes), 'scene_list')
    union = np.zeros_like(valid)
    for s in scenes:
        m = SCENE.fullmatch(s)
        check(m and dt.datetime.strptime(m[5], '%Y%m%dT%H%M%S').date() == day, 'scene_date')
        union |= footprint(g, m)
    check(not np.any(valid & ~union), 'cells_outside_tiles')
    return d, x, b, area, scenes


def anniversary(day, back):
    year = day.year-back
    return day.replace(year=year, day=min(day.day, calendar.monthrange(year, day.month)[1]))


def windows(day, history):
    """Only actual earlier dates, grouped by anniversary, even across New Year."""
    recent, seasons = [], {}
    for frame in history:
        t = DAY(frame[0])
        if t >= day:
            continue
        if (day-t).days <= SPAN:
            recent.append(frame)
        for offset in (1, 2, 3):
            anchor = anniversary(day, offset)
            if abs((anchor-t).days) <= WINDOW:
                seasons.setdefault(str(anchor), []).append(frame)
                break
    recent.sort(key=lambda f: f[0], reverse=True)
    return recent, seasons


def med(arrays):
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', category=RuntimeWarning)
        return np.nanmedian(arrays, axis=0)


def compare(g, x, arrays, count):
    if not arrays:
        return 0, 0., None
    ref = np.asarray(arrays)
    valid = np.isfinite(x) & (np.isfinite(ref).sum(axis=0) >= count)
    w = g['weights']
    n, c = int(valid.sum()), float(w[valid].sum())
    if n < MIN_N or c < MIN_AREA:
        return n, c, None
    delta = np.full_like(x, np.nan)
    delta[valid] = x[valid]-np.median(ref[:, valid], axis=0) if count == len(ref) else x[valid]-med(ref[:, valid])
    changed = float(w[delta >= THRESHOLD].sum())
    obj = dict(n=n, coverage=round(c, 5), delta_median=round(float(np.nanmedian(delta)), 5),
               threshold=THRESHOLD, fraction=round(changed/c, 5),
               anomaly_km2=round(changed*g['area'], 3),
               whole_lake_bounds=[round(changed, 5), round(min(1., 1-c+changed), 5)],
               sensitivity={str(t): round(float(w[delta >= t].sum())/c, 5) for t in (.03, .05, .1)})
    return n, c, obj


def metrics(g, frame, history):
    d, x, aux, area, scenes = frame
    day = DAY(d)
    recent, seasons = windows(day, history)
    prev = recent[:1]
    annual = [med([f[1] for f in frames]) for frames in seasons.values()]
    gaps = {}
    results, support = {}, {}
    for key, arrays, need, why in (
            ('change', [f[1] for f in prev], 1, 'no_previous_45d'),
            ('season', annual, 2, 'under_two_prior_seasons'),
            ('recent', [f[1] for f in recent], 2, 'under_two_prior_dates_45d')):
        n, c, obj = compare(g, x, arrays, need)
        support[key] = [n, round(c, 7)]
        results[key] = obj
        if obj is None:
            gaps[key] = why if len(arrays) < need else ('few_common_cells' if n < MIN_N else 'low_common_area')
    lag = (day-DAY(prev[0][0])).days if prev else None
    rate = None
    if results['change']:
        rate = round(float(np.nanmedian(x-prev[0][1]))/lag, 6)
    row = dict(date=d, scenes=scenes, cells=int(np.isfinite(x).sum()), coverage=round(area, 7),
               ndci_median=round(float(np.nanmedian(x)), 6),
               change_per_day=rate, change_days=lag,
               season_delta_median=(results['season'] or {}).get('delta_median'),
               sd=round(float(np.nanstd(x)), 5),
               recent_fraction=(results['recent'] or {}).get('fraction'),
               support=support, recent_dates=[f[0] for f in recent],
               season_dates={a: sorted(f[0] for f in v) for a, v in seasons.items()}, gaps=gaps)
    return row, results


def observed_before(lake, issued_at):
    """Strict replay. Unknown publication time is never assumed to be contemporaneous."""
    check(isinstance(issued_at, dt.datetime) and issued_at.utcoffset() is not None, 'timezone_required')
    cutoff = issued_at.astimezone(dt.timezone.utc)
    result = []
    for row in lake['days']:
        stamp = row['comparisons_created']
        if not stamp or DAY(row['date']) >= cutoff.date():
            continue
        available = dt.datetime.fromisoformat(stamp)
        check(available.utcoffset() is not None, 'catalog_timezone_required')
        if available <= cutoff:
            result.append(row)
    return result


def discover():
    files = collections.defaultdict(list)
    for p in sorted(RAW.iterdir()):
        m = re.fullmatch(r'(?:p(\d+)|frame(\d+)_(?:s2|\d{4}))', p.name)
        if m and p.is_file():
            files[int(m[1] or m[2])].append(p)
    for p in sorted((RAW/'ndci').glob('*')):
        if p.is_file() and p.name.split('_')[0].isdigit():
            files[int(p.name.split('_')[0])].append(p)
    for p in sorted((CACHE/'lakes').glob('*/*')):
        if p.parent.name.isdigit() and (p.name == 'AlgaDoc-polygon.json' or p.name.endswith('.json.gz')):
            files[int(p.parent.name)].append(p)
    return files


def relative(p):
    return 'research/'+str(p.relative_to(RAW)) if p.is_relative_to(RAW) else 'optical/'+str(p.relative_to(CACHE))


def inputs(i, paths, cutoff, issues, hashes):
    def read(p):
        b = p.read_bytes()
        hashes[relative(p)] = digest(b)
        return json.loads(gzip.decompress(b) if p.suffix == '.gz' else b)
    def issue(p, why, day=None):
        issues.append(dict(hydrolakes=i, source=relative(p) if p else None, date=day, reason=str(why)[:100]))
    geom = [p for p in paths if p.name in (f'p{i}', 'AlgaDoc-polygon.json')]
    if not geom:
        issue(None, 'no_polygon')
        return None, {}, []
    try:
        g, desc = geometry(i, read(geom[0]))
        for p in geom[1:]:
            check(geometry(i, read(p))[0]['grid_id'] == g['grid_id'], 'incompatible_polygons')
    except Exception as exc:
        issue(geom[0], exc)
        return None, {}, []
    days, sources, publication, resolutions, qa = {}, {}, {}, {}, {}
    # Dated research exports overlap by design. Validate every frame first, then
    # retain the original acquisition set for that day. Never mix grids or tiles.
    snapshots, overlaps = set(), []
    for p in paths:
        if p in geom:
            continue
        try:
            data = read(p)
            key = created = resolution = degraded = None
            if p.is_relative_to(CACHE):
                key = data['grid_sha256']
                check(key and data['hydrolakes'] == i, 'cache_key')
                created, resolution = data['created'], data['resolution_m']
                meta, f = data['metadata'], data['frame']
                check(resolution in (20,40,80,160), 'unsupported_resolution')
                # First run rejected every degraded tile before reading any block.
                degraded = max(m.get('s2:degraded_msi_data_percentage', 0) for m in meta)
                check(0 <= degraded <= .05, 'degraded_scene')
                check(len(meta) == len(f[4]) and len(meta) > 0, 'missing_scene_metadata')
                check(created == max(m['created'] for m in meta), 'publication_time')
                check(all(m['datetime'][:10] == f[0] and 0 <= m['eo:cloud_cover'] <= 85 and
                          f[0] <= m['created'][:10] <= str(cutoff) for m in meta), 'catalog_date_or_qa')
                data = [f]
            check(isinstance(data, list) and data, 'no_frames')
        except Exception as exc:
            issue(p, exc)
            continue
        for f in data:
            try:
                row = validate(g, f, cutoff, key)
                d = row[0]
                origin = relative(p)
                if p.parent == RAW/'ndci':
                    check((origin,d) not in snapshots, 'duplicate_in_one_snapshot')
                    snapshots.add((origin,d))
                if d in days:
                    pattern = rf'research/ndci/{i}_\d{{4}}-\d{{2}}-\d{{2}}'
                    if re.fullmatch(pattern, sources[d]) and re.fullmatch(pattern, origin):
                        earlier, later = DAY(sources[d][-10:]), DAY(origin[-10:])
                        check(earlier < later <= cutoff, 'invalid_snapshot_order')
                        check(set(row[4]) & set(days[d][4]), 'unrelated_scene_sets')
                        overlaps.append(dict(date=d,kept=sources[d],alternate=origin,
                            retained_coverage=days[d][3],alternate_coverage=row[3],
                            alternate_scenes=list(row[4])))
                        continue
                    issue(p, 'duplicate_keep_best_coverage', d)
                    if days[d][3] >= row[3]:
                        continue
                days[d] = row
                sources[d] = relative(p)
                publication[d] = created
                resolutions[d] = resolution
                qa[d] = degraded
            except Exception as exc:
                issue(p, exc, f[0] if isinstance(f, list) and f and isinstance(f[0], str) else None)
    if len(set(resolutions.values())) > 1:
        issue(None, 'incompatible_sampling')
        return None, {}, []
    frames = [days[d] for d in sorted(days)]
    if overlaps:
        desc['overlapping_exports'] = overlaps
    desc.update(hydrolakes=i, polygon=relative(geom[0]), grid_validation='recorded' if frames and None not in resolutions.values() else 'reconstructed',
                reflectance_m=next(iter(resolutions.values()), None),
                days=[], gaps=[] if frames else ['no_valid_frames'])
    for j, frame in enumerate(frames):
        row, _ = metrics(g, frame, frames[:j])
        deps = [frame[0], *row['recent_dates'], *sum(row['season_dates'].values(), [])]
        stamps = [publication[d] for d in deps]
        row.update(source=sources[frame[0]], max_tile_degraded_pct=qa[frame[0]], catalog_created=publication[frame[0]],
                   comparisons_created=max(stamps) if all(stamps) else None)
        desc['days'].append(row)
    return g, desc, frames


def compile_history(cutoff, files=None):
    lakes, issues, hashes = [], [], {}
    for i, paths in sorted((discover() if files is None else files).items()):
        g, desc, frames = inputs(i, paths, cutoff, issues, hashes)
        if g is not None:
            lakes.append(desc)
    days = [a for lake in lakes for a in lake['days']]
    dates = sorted({r['date'] for r in days})
    counts = {key:sum(r[key] is not None for r in days) for key in
              ('change_per_day', 'season_delta_median', 'sd', 'recent_fraction')}
    stats = dict(lakes=sum(bool(l['days']) for l in lakes), polygons=len(lakes), lake_days=len(days),
                 dates=len(dates), first=dates[0] if dates else None, last=dates[-1] if dates else None,
                 metrics=counts, issues=len(issues))
    return dict(schema='AlgaDoc-optical-history/1', as_of=str(cutoff), sensor='Sentinel-2 L2A',
                collection='sentinel-2-c1-l2a', stac=spatial.S2, polygon_source=spatial.HYDRO,
                minimum_cells=MIN_N, minimum_coverage=MIN_AREA, recent_days=SPAN, threshold=THRESHOLD,
                season_offsets=[1,2,3], season_half_window=WINDOW, support_columns=['cells','area_fraction'],
                stats=stats, lakes=lakes, issues=issues, inputs_sha256=hashes)


def pinned(obj):
    names = set(obj['inputs_sha256'])
    files = {i:[p for p in paths if relative(p) in names] for i, paths in discover().items()}
    return {i:paths for i, paths in files.items() if paths}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--as-of', type=DAY, required=True)
    parser.add_argument('--verify', action='store_true', help='rebuild just the pinned inputs, compare byte-for-byte')
    args = parser.parse_args()
    check(args.as_of <= spatial.utc(), 'future_cutoff')
    files = None
    if args.verify:
        existing = json.loads(gzip.decompress(DEST.read_bytes()))
        files = pinned(existing)
    obj = compile_history(args.as_of, files)
    print(json.dumps(obj['stats']))
    for issue in obj['issues']:
        print(issue)
    check(obj['stats']['lake_days'] > 0, 'no_observations')
    if args.verify:
        check(pack(existing) == pack(obj), 'input_or_result_changed')
        print('Verified pinned inputs and recomputed all rows.')
    else:
        save(DEST, obj)


if __name__ == '__main__':
    main()
