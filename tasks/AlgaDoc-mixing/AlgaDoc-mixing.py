"""AlgaDoc • Signed point-depth temperature contrasts, offline, Python 3.10+."""
import argparse
from collections import Counter, defaultdict
import csv
import datetime
import gzip
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / 'modules/outlook/data'
RAW = Path.home() / '.cache/algadoc/research/wqp'
OUTPUT = HERE / 'AlgaDoc-contrasts.json.gz'
AUDIT = HERE / 'AlgaDoc-audit.json'
VESLA = HERE / 'AlgaDoc-VESLA.zip'


def water_portal(folder):
    """Recheck original observations for fields lost in the station export."""
    with ZipFile(DATA/'AlgaDoc-stations.zip') as archive:
        locations = json.loads(archive.read('locations'))
        eligible = {}
        for name in archive.namelist():
            if not name.startswith('temperature/'):
                continue
            lake = name.split('/')[1]
            for d, site, value, unit, z, zu, method, key, fraction, local, tz in json.loads(archive.read(name)):
                if (z and local and tz and unit == 'deg C' and zu == 'm' and method and key
                        and locations[site][0] == lake):
                    eligible[site, d, local, tz, z, method, key, fraction, value] = lake
    inputs = sorted(folder.glob('temp-*.zip'))
    if not inputs:
        raise FileNotFoundError('Restore research/wqp/temp-*.zip first')
    for path in inputs:
        with ZipFile(path) as archive:
            rows = csv.reader(io.TextIOWrapper(archive.open('result.csv'), encoding='utf-8-sig'))
            headers = next(rows)
            if [headers[k] for k in (2, 12, 15, 17, 21, 31, 33, 46, 51)] != [
                    'ActivityIdentifier', 'ActivityDepthHeightMeasure/MeasureValue',
                    'ActivityTopDepthHeightMeasure/MeasureValue', 'ActivityBottomDepthHeightMeasure/MeasureValue',
                    'MonitoringLocationIdentifier', 'CharacteristicName', 'ResultMeasureValue',
                    'ResultDepthHeightMeasure/MeasureValue', 'ResultAnalyticalMethod/MethodIdentifier']:
                raise ValueError('Changed portal CSV format')
            for r in rows:
                if not (r[3].startswith('Field Msr/Obs') and r[4] == 'Water' and r[13] == 'm'
                        and r[14] in ('', 'SURFACE') and not any(r[15:19]) and not any(r[46:49])
                        and not r[30] and r[31] == 'Temperature, water' and r[33] and r[34] == 'deg C'
                        and not r[35] and r[36] in ('Final', 'Accepted', 'Validated') and not r[37]
                        and r[38] == 'Actual' and r[9] in ('', r[6]) and r[10] in ('', r[7])
                        and r[11] in ('', r[8])):
                    continue
                try:
                    value = float(r[33])
                except ValueError:
                    continue
                key = (r[21], r[6], r[7], r[8], r[12], r[51], r[2], r[32], value)
                if key in eligible:
                    site = r[21]
                    lake, _, lat, lon, crs = locations[site]
                    event = (lake, 'United States', 'WQP', site, lat, lon, crs, r[6], r[7], r[8],
                             r[51], r[14] or 'unspecified',
                             (r[0], r[3], r[19], r[32], r[52], r[1], r[53], r[26], r[29]))
                    yield event, (float(r[12]), value, r[2])


def act():
    with ZipFile(DATA/'AlgaDoc-field-samples.zip') as archive:
        for lake in archive.namelist():
            for r in json.loads(archive.read(lake)):
                if not (r['country'] == 'Australia' and r.get('source_file') == 'auact.csv'
                        and r['hylak_id'] == lake and r['metric'] == 'temperature' and r['unit'] == '°C'
                        and r['station_kind'] == 'station' and r['spatial_status'] == 'within'
                        and r['sampling'] == 'depth' and r['depth_top_m'] and not r['depth_bottom_m']
                        and r['method'] == 'digital probe' and r['time_local']):
                    continue
                event = (lake, 'Australia', 'ACT', r['station'], float(r['lat']), float(r['lon']),
                         'WGS84', r['date'], r['time_local'], 'local', r['method'], 'depth', ())
                yield event, (float(r['depth_top_m']), float(r['value']), r['id'])


def vesla():
    """A visit ID, sample ID and temperature determination must identify the archived shallow measurement."""
    with ZipFile(DATA/'AlgaDoc-field-samples.zip') as archive:
        linked = {r['source_record']: r for lake in archive.namelist() for r in json.loads(archive.read(lake))
                  if r['country'] == 'Finland' and r['station_kind'] == 'station' and r['sampling'] == 'depth'
                  and r['spatial_status'] == 'within' and r['hylak_id'] == lake and r['metric'] == 'temperature'
                  and r['flag'] == 'unflagged' and r['unit'] == '°C' and not r['depth_bottom_m']
                  and r['method'] == 'TEMP;; (383)' and float(r['depth_top_m']) <= 1}
    groups = defaultdict(list)
    anchors = set()
    seen, identity, invalid = set(), {}, set()
    with ZipFile(VESLA) as z:
        pages = json.loads(z.read('AlgaDoc-manifest.json'))
        for name, meta in pages.items():
            raw = z.read(name)
            if hashlib.sha256(raw).hexdigest() != meta['sha256']:
                raise ValueError(name)
            results = json.loads(raw)['value']
            if len(results) != meta['rows']:
                raise ValueError('Incomplete VESLA page')
            for r in results:
                rid = f"{r['Sampling_id']}/{r['Sample_Id']}/{r['Determination_Id']}"
                if rid in seen or r['Site_Id'] not in meta['sites']:
                    raise ValueError(f'Duplicate or unrelated VESLA record {rid}')
                seen.add(rid)
                identity_key = (r['Site_Id'], r['Time'])
                if identity.setdefault(r['Sampling_id'], identity_key) != identity_key:
                    raise ValueError('One VESLA visit has multiple times or sites')
                if not (r['Determination_Id'] == 383 and r['DeterminationCode'] == 'TEMP;;'
                        and r['AnalyteCode'] == 'TEMP' and r['Unit'] == '°C' and r['Flag'] is None
                        and r['SampleDepthUpper_m'] is not None and r['Value'] is not None
                        and 0 <= r['Value'] <= 45
                        and r['Sampling_id'] and r['Sample_Id']):
                    invalid.add(r['Sampling_id'])
                    continue
                if r['SampleDepthLower_m'] is not None:
                    continue
                when = datetime.datetime.fromisoformat(r['Time'])
                if not when.tzinfo or not '2023-01-01' <= r['Time'][:10] < '2026-12-27':
                    continue
                site = r['Site_Wide']
                y, x = (float(site['CoordEUREFFIN_WGS84_'+axis]) for axis in ('Lat','Long'))
                host = 'VESLA:' + str(r['Site_Id'])
                key = (host, r['Time'], r['Sampling_id'], y, x, site['SiteRadius_m'])
                depth = float(r['SampleDepthUpper_m'])
                groups[key].append((depth, r['Value'], rid))
                a = linked.get(rid)
                if (a and a['station'] == host and float(a['lat']) == y and float(a['lon']) == x
                        and a['date'] == str(when.date()) and a['time_local'] == when.timetz().isoformat()
                        and float(a['depth_top_m']) == depth and float(a['value']) == r['Value']
                        and float(a['radius_m'] or 0) == float(site['SiteRadius_m'] or 0)):
                    anchors.add((key, rid, a['hylak_id']))
    for key, rid, lake in sorted(anchors):
        site, timestamp, visit, y, x, radius = key
        points = sorted(groups[key])
        if points[0][2] != rid or visit in invalid:
            continue
        when = datetime.datetime.fromisoformat(timestamp)
        event = (lake, 'Finland', 'VESLA', site, y, x, 'WGS84', str(when.date()),
                 when.time().isoformat(), when.timetz().isoformat()[-6:], 'TEMP;; (383)',
                 'depth', (visit, radius))
        for point in points:
            yield event, point


def pair(points):
    points = sorted(points)
    if (len(points) < 2 or len({z for z, _, _ in points}) != len(points)
            or len({key for _, _, key in points}) != len(points)
            or not all(0 <= z < 2000 and -2 <= t <= 45 and key for z, t, key in points)):
        return None
    a, b = points[0], points[-1]
    if a[0] > 1 or b[0] - a[0] < 1:
        return None
    return dict(upper_m=a[0], lower_m=b[0], upper_c=a[1], lower_c=b[1], depths=len(points),
                delta_c=round(a[1]-b[1], 6), ids=[a[2], b[2]])


def review_inversion(points):
    """Local review rule, not a physical test for overturn or stability."""
    levels = sorted(points)
    return any(lower > 4 and lower - upper > 2
               for (_, upper, _), (_, lower, _) in zip(levels, levels[1:]))


def build(folder):
    groups = defaultdict(list)
    for source in (act(), water_portal(folder), vesla()):
        for event, point in source:
            groups[event].append(point)
    results = defaultdict(list)
    withheld = []
    usable = {event: contrast for event, points in groups.items() if (contrast := pair(points))}
    station_times = Counter((e[2], e[3], e[7], e[8], e[9]) for e in usable)
    coordinate_times = Counter((e[4], e[5], e[7], e[8], e[9]) for e in usable)
    act_times = Counter((e[7],e[8]) for e in groups if e[2] == 'ACT')
    for event, contrast in sorted(usable.items()):
        lake, country, source, site, lat, lon, crs, date, local, tz, method, reference, context = event
        if not site or not local or date < '2023-01-01':
            raise ValueError('Invalid event')
        cause = None
        if datetime.time.fromisoformat(local) <= datetime.time(0, 1):
            cause = 'possible_placeholder_time'
        elif source == 'ACT' and act_times[date, local] > 1:
            cause = 'same_time_at_multiple_ACT_sites'
        elif (station_times[source, site, date, local, tz] != 1
              or coordinate_times[lat, lon, date, local, tz] != 1):
            cause = 'ambiguous_visit'
        elif review_inversion(groups[event]):
            cause = 'strong_inversion_above_4C_review'
        if cause:
            withheld.append(dict(reason=cause, lake=lake, station=site, date=date,
                                 time_local=local, ids=contrast['ids']))
            continue
        extra = {}
        if source == 'WQP':
            extra.update(organization=context[5], project=context[2], method_context=context[4],
                         method_name=context[6], depth_basis='reported_activity_depth')
        if source == 'VESLA':
            extra.update(visit=context[0], station_radius_m=context[1])
        results[lake].append(dict(country=country, source=source, station=site, lat=lat, lon=lon,
                                  datum=crs, date=date, time_local=local, tz=tz, method=method,
                                  depth_reference=reference, **contrast, **extra))
    return {lake: sorted(rows, key=lambda r: (r['date'], r['time_local'], r['station']))
            for lake, rows in results.items()}, withheld


def audit(data, withheld, folder, payload):
    rows = [(i, r) for i, items in data.items() for r in items]
    def counts(records):
        return dict(pairs=len(records), lakes=len({i for i,r in records}),
                    lake_days=len({(i,r['date']) for i,r in records}),
                    stations=len({r['station'] for i,r in records}),
                    first=min(r['date'] for i,r in records), last=max(r['date'] for i,r in records))
    def sha(p):
        return hashlib.sha256(p.read_bytes()).hexdigest()
    with ZipFile(VESLA) as z:
        pages = json.loads(z.read('AlgaDoc-manifest.json'))
        raw = [r for page in pages for r in json.loads(z.read(page))['value']]
    return dict(total=counts(rows), countries={c: counts([(i,r) for i,r in rows if r['country']==c])
                for c in sorted({r['country'] for i,r in rows})},
                by_year=dict(sorted(Counter(r['date'][:4] for _,r in rows).items())),
                vesla_raw=dict(temperature_results=len(raw), stations=len({r['Site_Id'] for r in raw}),
                               visits=len({r['Sampling_id'] for r in raw}),
                               depth_gt_2m=sum(float(r['SampleDepthUpper_m'])>2 for r in raw)),
                output_json_sha256=hashlib.sha256(payload).hexdigest(),
                source_archives_sha256={p.name: sha(p) for p in [VESLA, *sorted(folder.glob('temp-*.zip'))]},
                withheld_counts=Counter(r['reason'] for r in withheld),
                withheld=withheld)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wqp', type=Path, default=RAW)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    data, withheld = build(args.wqp)
    payload = json.dumps(data, separators=(',', ':'), allow_nan=False).encode()
    report = audit(data, withheld, args.wqp, payload)
    if args.check:
        if gzip.decompress(OUTPUT.read_bytes()) != payload or json.loads(AUDIT.read_bytes()) != report:
            raise ValueError('AlgaDoc contrasts differ from stored results')
    else:
        OUTPUT.write_bytes(gzip.compress(payload, mtime=0))
        AUDIT.write_text(json.dumps(report, indent=1) + '\n')
    for country in sorted({r['country'] for items in data.values() for r in items}):
        records = [(i, r) for i, items in data.items() for r in items if r['country'] == country]
        print(country, len(records), sorted(set(i for i, r in records)),
              len(set(r['station'] for i, r in records)), min(r['date'] for i, r in records),
              max(r['date'] for i, r in records))
