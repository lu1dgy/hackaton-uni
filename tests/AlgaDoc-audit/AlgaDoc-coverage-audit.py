"""Independent offline checks of one dated AlgaDoc release. No application imports or network.

Run with Python 3.10+ from any directory. The optional --matrices DIR check also needs
NumPy and the matrix.npy and modstudy.npy inputs used to train the release.
"""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import date, timedelta
import gzip
import json
from pathlib import Path
import os
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'modules/outlook/data'
ASSETS = ROOT / 'design/globe/assets'
SENSORS = {'aqua': 9, 'olci': 3, 'glcd': 3}
OPTICAL = ('change_per_day', 'season_delta_median', 'sd', 'recent_fraction')


def read(key):
    path = DATA / f'AlgaDoc-{key}.json'
    raw = path.read_bytes() if path.exists() else gzip.decompress(path.with_suffix('.json.gz').read_bytes())
    return json.loads(raw)


def records(key):
    with ZipFile(DATA / f'AlgaDoc-{key}.zip') as archive:
        for name in archive.namelist():
            if name != 'locations':
                yield name, json.loads(archive.read(name))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def observations(issued):
    start = '2023-01-01'
    first = str(issued - timedelta(days=30))
    last = str(issued)
    months = {f'{y}-{m:02}' for y in range(2023, issued.year+1) for m in range(1, 13)
              if f'{y}-{m:02}' <= last[:7]}
    history, fresh, eligible = defaultdict(set), defaultdict(set), defaultdict(set)
    def register(key, i, d):
        require(start <= d <= last, f'Out-of-period observation {i} {key} {d}')
        history[i].add(d)
        if first <= d:
            fresh[key].add(i)

    index = read('observation-index')
    seen = set()
    for file, series in records('measurements'):
        key, i = file.split('/')
        days = [r[0] for r in series]
        require(days and days == sorted(set(days)), f'Missing or duplicate dates in {file}')
        stored = index[i][key]
        require(stored['n'] == len(days) and stored['latest'] == series[-1]
                and (stored['start'], stored['end']) == (days[0], days[-1]), f'Wrong index {file}')
        missing = months - {d[:7] for d in days}
        require(set(stored['missing_months']) == missing, f'Calendar mismatch {file}')
        seen.add((key, i))
        for d, n, total, value, *_ in series:
            register(key, i, d)
            age = (issued - date.fromisoformat(d)).days
            if not SENSORS[key] <= age <= 30:
                continue
            if key != 'glcd' and n < max(3, .25 * total):
                continue
            if key == 'aqua' and not -2 <= value <= 45:
                continue
            if key == 'olci' and not .01 <= value <= 300:
                continue
            eligible[key].add(i)
    require(seen == {(k,i) for i,v in index.items() for k in SENSORS if k in v},
            'Unexpected satellite index entries')
    if (DATA / 'AlgaDoc-water-context.zip').is_file():
        meta = read('water-context')
        seen_ids=set()
        for i, pack in records('water-context'):
            samples=pack['observations']
            require(len(samples)==meta[i].get('chemistry',{}).get('n',0), f'Wrong chemistry count for {i}')
            for sample in samples:
                r=dict(zip(pack['columns'],sample,strict=True))
                require(r['id']not in seen_ids and r['qualifier']in ('eq','lt'), f'Invalid ID or qualifier for {i}')
                seen_ids.add(r['id'])
                require((r['qualifier']=='eq')==bool(r['value']) and bool(r['value'])!=bool(r['reported_bound']), f'Invalid bound for {i}')
                register('Chemistry',i,r['date'])
        require(len(seen_ids)==read('water-audit')['chemistry']['rows'],'Chemistry archive is incomplete')
    if (DATA / 'AlgaDoc-alpine.zip').is_file():
        idx = read('alpine-index')
        expected = {f'{k}/{i}' for i, site in idx.items() for k in site['series']}
        for name, samples in records('alpine'):
            kind, i = name.split('/')
            require(name in expected, 'Unexpected Alplakes series')
            expected.remove(name)
            require([r[0] for r in samples] == sorted(set(r[0] for r in samples)), 'Duplicate Alplakes date')
            observed = 0
            for d, mean, n, total, stamp, scene, p10, p90 in samples:
                require(d == stamp[:10] and max(3, .25*total) <= n <= total and p10 <= p90, 'Alplakes quality')
                if d >= start:
                    register('Alplakes '+kind, i, d)
                    observed += 1
            require(idx[i]['series'][kind]['n'] == observed, 'Alplakes totals')
        require(not expected, 'Missing Alplakes series')
    deep = Counter()
    for src in ('stations', 'GEMS-recent', 'surveys', 'field-samples'):
        for name, rows in records(src):
            i = name.split('/')[-1]
            for row in rows:
                if src == 'field-samples':
                    require(i == row['hylak_id'], f'Station attached to another lake {i}')
                    if row['metric'] == 'temperature' and float(row['depth_top_m'] or 0) >= 5:
                        deep['regional'] += 1
                    register('station', i, row['date'])
                else:
                    if (name.startswith('temperature/') and row[5] == 'm'
                            and float(row[4] or 0) >= 5):
                        deep['WQP_metres'] += 1
                    register('station', i, row[0])
    deep['Atitlan'] = sum(float(row[1]) >= 5 for row in read('Atitlan')['profiles'])
    for i, site in read('optical-history').items():
        dates = set()
        for row in sorted(site['days'], key=lambda r:r['date']):
            d = row['date']
            # Earlier optical images may supply a reference season. They are outside
            # the reporting interval but still participate in the causality checks.
            if d >= start:
                register('Sentinel-2', i, d)
            previous = set(row['recent_dates'])
            require(d not in dates and previous <= dates and all(
                0 < (date.fromisoformat(d) - date.fromisoformat(p)).days <= 45 for p in previous
            ), f'Invalid paired dates {i} {d}')
            require(row['recent_fraction'] is None or len(previous) >= 2, f'Unpaired area {i} {d}')
            seasons = [items for items in row['season_dates'].values() if items]
            require(all(set(items) <= dates for items in seasons), f'Non-causal season {i} {d}')
            require(row['season_delta_median'] is None or len(seasons) >= 2, f'Missing season {i} {d}')
            dates.add(d)
    if (DATA / 'AlgaDoc-levels.json.gz').exists():
        levels = read('levels')
        require(levels['datum'] == 'EGM2008', 'Unexpected level datum')
        for i, lake in levels['lakes'].items():
            for series in lake['series']:
                rows = series['rows']
                dates = [row[0] for row in rows]
                require(len(dates) > 0 and dates == sorted(set(dates)), f'Level dates for {i}')
                for d, _, _, height, relative, error, preliminary in rows:
                    require(0 <= error <= .5 and preliminary in (0,1)
                            and abs(height-relative-series['offset_egm2008_m']) <= .020001,
                            f'Inconsistent level for {i} on {d}')
                    register('NASA USDA GWM', i, d)
                if series.get('latest_change'):
                    a, b = rows[-2:]
                    delta = (date.fromisoformat(b[0])-date.fromisoformat(a[0])).days
                    require(b[2]-a[2] == 1 and abs(delta-series['period_days']) <= 1
                            and series['latest_change'] == [a[0], b[0], delta, round(b[3]-a[3], 2)]
                            and bool(series['latest_change_provisional']) == bool(a[6] or b[6]),
                            f'Invalid level change for {i}')
    for path in DATA.glob('AlgaDoc-spatial-*.json'):
        site = json.loads(path.read_bytes())
        i = path.stem.rsplit('-', 1)[-1]
        for key, src in [('thermal', 'Landsat'), ('optical', 'Sentinel-2'), ('seasonal', 'Sentinel-2')]:
            for frame in site.get(key, []):
                if frame['date'] >= start:
                    register(src, i, frame['date'])
    return history, fresh, eligible, deep


def periods(catalogue, history, issued, counts):
    path = DATA / 'AlgaDoc-periods.csv'
    if not path.exists():
        return
    months = {f'{y}-{m:02}' for y in range(2023, issued.year+1) for m in range(1,13)
              if f'{y}-{m:02}' <= str(issued)[:7]}
    seen = set()
    forecasts = {14:set(), 30:set()}
    with path.open(encoding='utf-8-sig') as file:
        for row in csv.DictReader(file):
            i = row['HydroLAKES']
            require(i not in seen, f'Duplicate monthly coverage {i}')
            seen.add(i)
            dates = history.get(i, set())
            require(len(dates) == int(row['since_2023_days'])
                    and min(dates, default='') == row['first']
                    and max(dates, default='') == row['last'], f'Incorrect days for {i}')
            grouped = Counter(day[:7] for day in dates)
            require(len(grouped) == int(row['sampled_months'])
                    and len(months-grouped.keys()) == int(row['missing_months'])
                    and all(grouped[m] == int(row[m]) for m in months), f'Incorrect months for {i}')
            for h in forecasts:
                if int(row[f'temperature_{h}']):
                    forecasts[h].add(i)
    require(seen == catalogue, 'Monthly coverage catalogue differs')
    for h, ids in forecasts.items():
        require(len(ids) == counts.get(f'temperature_{h}', 0), f'Temperature coverage {h}')


def coverage(catalogue, issued):
    with (DATA / 'AlgaDoc-coverage.csv').open(encoding='utf-8-sig') as file:
        rows = list(csv.DictReader(file))
    metrics = read('coverage')['metrics']
    require({m['metric'] for m in metrics} == set(range(1,14)), 'Incomplete metric inventory')
    report = {}
    for metric in metrics:
        k = metric['metric']
        group = [r for r in rows if int(r['metric_id']) == k]
        linked = [r for r in group if r['HydroLAKES_ids']]
        ids = {i for r in linked for i in r['HydroLAKES_ids'].split('|')}
        countries = {r['country_or_territory'] for r in group} - {'Unassigned'}
        require(len(ids) == metric['lakes'] and countries == set(metric['country_list'])
                and len(countries) == metric['countries'], f'Summary mismatch on metric {k}')
        require(all(r['first_date'] <= r['last_date'] <= str(issued) for r in group),
                f'Out-of-period source in metric {k}')
        latest = max((r.get('linked_last', r['last_date']) for r in linked), default=None)
        if 'linked' in metric:
            for row in group:
                require(0 <= int(row['linked_count']) <= int(row['observations'])
                        and bool(int(row['linked_count'])) == bool(row['HydroLAKES_ids']),
                        f'Linked count for metric {k}')
            require(metric['linked']['end'] == latest and metric['linked']['start'] ==
                    min((r['linked_first'] for r in linked), default=None),
                    f'Linked and unlinked date ranges confused in metric {k}')
        report[k] = dict(ids=len(ids), outside_catalogue=len(ids-catalogue),
                         countries=len(countries), countries_with_linked_rows=len(
                             {r['country_or_territory'] for r in linked} - {'Unassigned'}),
                         latest_source=metric['end'],
                         latest_linked=latest)
    return report


def audit():
    asset = json.loads((ASSETS / 'AlgaDoc-outlook.json').read_bytes())
    issued = date.fromisoformat(asset['issued'])
    catalogue = set(asset['catalogue'])
    support = read('support')
    require(support['counts'] == asset['counts'] and support['issued'] == str(issued),
            'API and interface issue or counts differ')
    require(asset['coverage'] == read('coverage'), 'Published coverage and interface differ')
    taxa = {r['code'] for r in json.loads((ROOT / 'modules/risk/species.json').read_bytes())}
    require(len(taxa) >= 89 and set(json.loads((ASSETS / 'AlgaDoc-taxa.json').read_bytes())) == taxa,
            'Taxon codes differ from reference')
    history, fresh, eligible, deep = observations(issued)
    recent = set().union(*fresh.values()) & catalogue
    prefiltered = set().union(*eligible.values()) & catalogue
    counts = Counter()
    none, both, seen, no_history = set(), set(), set(), set()
    with (DATA / 'AlgaDoc-outlook.csv').open(encoding='utf-8-sig') as file:
        for row in csv.DictReader(file):
            i = row['hydrolakes']
            require(i not in seen and row['issue_UTC'] == str(issued), f'Duplicate or wrong issue {i}')
            seen.add(i)
            modes = set()
            for h in (14, 30):
                status, p, source, d = (row[f'{k}{h}'] for k in ('status','p','mode','input'))
                require((status == 'ok') == bool(p) and (not p or 0 <= float(p) <= 1),
                        f'Invalid probability {i} {h}')
                if status != 'ok':
                    require(not d and not source, f'Unsupported forecast with method {i} {h}')
                    continue
                modes.add(source)
                counts[f'{h}_ok'] += 1
                start = issued + timedelta(days=h)
                require(row[f'week{h}_start'] == str(start) and row[f'week{h}_end'] ==
                        str(start+timedelta(days=6)), f'Target window mismatch {i} {h}')
                if source in ('atmosphere', 'power'):
                    require(d == str(issued-timedelta(days=5)), f'Weather delay {i} {h}')
                if source in SENSORS:
                    require(i in eligible[source], f'Ineligible satellite input {i} {h}')
                if d:
                    require(0 <= (issued-date.fromisoformat(d)).days <= 30, f'Stale input {i} {h}')
            if not modes:
                none.add(i)
            if row['status14'] == row['status30'] == 'no_history':
                no_history.add(i)
            if row['p14'] and row['p30']:
                both.add(i)
            counts['water_used'] += bool(modes & {'olci','aqua','glcd','recent'})
            counts['season_only'] += modes == {'season'}
            counts['fresh_any'] += bool(row['input14'] or row['input30'])
    require(seen == catalogue, 'CSV and interface catalogues differ')
    counts.update(unavailable=len(none), both=len(both), water_le30=len(recent),
                  observed_since_2023=len(catalogue & history.keys()))
    for name, count in counts.items():
        require(count == support['counts'][name],
                f"Incorrect count {name}, measured {count}, published {support['counts'][name]}")
    periods(catalogue, history, issued, support['counts'])
    return dict(issued=str(issued), catalogue=len(catalogue), counts=counts,
                fresh_by_source={k:len(fresh[k]&catalogue) for k in fresh},
                recent_without_forecast=len(recent&none), recent_both=len(recent&both),
                no_history_status_with_series=len(no_history & history.keys()),
                no_history_status_with_recent_water=len(no_history & recent),
                sensor_prechecks_both=len(prefiltered&both), temperature_ge_5m=deep,
                coverage=coverage(catalogue, issued))


def audit_commit(revision):
    """Use immutable Git blobs when background jobs are updating working-tree inputs."""
    global ROOT, DATA, ASSETS
    original = ROOT, DATA, ASSETS
    sha = subprocess.check_output(['git', 'rev-parse', '--verify', '--end-of-options',
                                   revision + '^{commit}'], cwd=ROOT, text=True).strip()
    paths = ['modules/outlook/data', 'modules/risk/species.json',
             'design/globe/assets/AlgaDoc-outlook.json', 'design/globe/assets/AlgaDoc-taxa.json']
    with TemporaryDirectory(prefix='AlgaDoc-audit-') as folder:
        base = Path(folder)
        cmd = ['git', 'archive', '--format=tar', sha, '--', *paths]
        env = dict(os.environ, GIT_LFS_SKIP_SMUDGE='1')
        with subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, env=env) as process:
            with tarfile.open(fileobj=process.stdout, mode='r|') as tar:
                for item in tar:
                    if item.isdir():
                        continue
                    target = base / item.name
                    require(item.isfile() and target.resolve().is_relative_to(base.resolve()), item.name)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with target.open('xb') as dst:
                        shutil.copyfileobj(tar.extractfile(item), dst)
            require(process.wait() == 0, 'Failed to read Git archive')
        try:
            ROOT, DATA, ASSETS = base, base / 'modules/outlook/data', base / 'design/globe/assets'
            return dict(revision=sha, **audit())
        finally:
            ROOT, DATA, ASSETS = original


def check_matrices(directory):
    import numpy as np
    epoch = date(2000,1,1)
    stats = {}
    for name, year in [('matrix',2020), ('modstudy',2022)]:
        a = np.load(directory / f'{name}.npy', allow_pickle=False, mmap_mode='r')
        lakes, issued, leads, held, n, _ = a[:,:6].T
        require(np.all(n>0), f'Empty weeks in {name}')
        for y in (year,year+1):
            cutoff = (date(y,1,1)-epoch).days
            require(not np.any((issued<cutoff)&(issued+leads+6>=cutoff)), f'Window leakage {name} {y}')
        train = (held==0)&(issued<cutoff)
        test = (held==1)&(issued>=cutoff)
        def tiles(mask):
            return set(zip((a[mask,8]+90)//5,(a[mask,9]+180)//5))
        require(not set(lakes[train]) & set(lakes[test]), f'Lake overlap {name}')
        require(not tiles(train) & tiles(test), f'Geographic overlap {name}')
        stats[name] = dict(rows=len(a), geographic_tiles=len(tiles(test)),
                           latest_target=str(epoch+timedelta(days=int((issued+leads+6).max()))))
    return stats


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--matrices', type=Path)
    parser.add_argument('--revision', help='Read inputs from a local commit, e.g. HEAD')
    args = parser.parse_args()
    result = audit_commit(args.revision) if args.revision else audit()
    if args.matrices:
        result['training'] = check_matrices(args.matrices)
    print(json.dumps(result, indent=2, ensure_ascii=False))
