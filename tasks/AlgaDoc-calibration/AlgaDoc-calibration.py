"""AlgaDoc offline match audit. Separate local models and field series. No automatic promotion."""
import argparse
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import math
import os
from pathlib import Path
import sys
import tarfile
import zipfile
from collections import Counter, defaultdict
from functools import lru_cache
from statistics import median

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIELD = ROOT / "tasks/AlgaDoc-field"
for variable in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS",
                 "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[variable] = "1"
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.stats import spearmanr
from modules.outlook.archive import CACHE, DATA, load, iso
from modules.outlook.forecast import read, archive
from modules.outlook.insitu import Shore
from modules.outlook.fresh import glcd, olci

CCI = 'Lakes_cci v2.1'
MOD = 'GLCD250-MOD Part 2'
OLCI = 'OLCI WFR CHL_NN'
POINT = OLCI + ' MAR_O_NT_003 pixel'
CUT = '2017-01-01'
SERIES = ('lake', 'product', 'source', 'station', 'method', 'depth')
inputs = {}
counts = defaultdict(Counter)
field_dates = defaultdict(set)
pairs = []
metadata = {}


def pin(path):
    with path.open('rb') as f:
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    key = ('cache/' + str(path.relative_to(CACHE)) if path.is_relative_to(CACHE)
           else str(path.relative_to(ROOT)))
    if key in inputs:
        assert inputs[key] == digest, f'Input changed during audit: {key}'
    inputs[key] = digest
    return path


def dataset(name):
    return zipfile.ZipFile(pin(DATA / f'AlgaDoc-{name}.zip'))


def document(path):
    return json.loads(pin(path).read_bytes())


def coordinate_distance(x, y, x2, y2):
    return math.hypot((x-x2) * math.cos(math.radians((y+y2)/2)), y-y2) * 111200


def provenance():
    for key, label in [('zenCCI', CCI), ('zenMOD2', MOD), ('gemmeta', 'GEMS')]:
        obj = document(CACHE / key)
        metadata[label] = dict(doi=obj['doi'], publication=obj['metadata']['publication_date'],
                               created=obj['created'], updated=obj['updated'])
        if label == MOD:
            stamp = document(CACHE / 'processed-1001.json')
            assert any([f['key'], f['checksum'], f['size']] == stamp for f in obj['files'])
            metadata[label]['batch'] = stamp
    assert metadata[MOD]['doi'] == '10.5281/zenodo.22912781'
    assert metadata[CCI]['doi'] == '10.5281/zenodo.20347115'
    with zipfile.ZipFile(CACHE / 'GFQA.zip') as gf:
        with gf.open('GEMStat_methods_metadata.csv') as f:
            row = next(r for r in csv.reader(io.TextIOWrapper(f, encoding='latin1'))
                       if r[:2] == ['Chl-a', '0'])
            assert row[2] == 'mg/l' and row[-1] == 'Undefined Analysis Method'
            metadata['GEMS']['method_0'] = row[-1]
        note = gf.read('README_output_format.txt').decode('latin1')
        assert '12:00 or 00:00 are default values' in note
        metadata['GEMS']['possible_default_times'] = ['12:00','00:00']
    for name in ['water.zip', 'GLCD.zip', 'GLCD-archive.json.gz', 'measurements.zip',
                 'GLERL.json.gz', 'Stone.json.gz', 'GEMS-audit.json', 'survey-index.json.gz']:
        pin(DATA / ('AlgaDoc-' + name))
    pin(HERE / 'AlgaDoc-protocol.md')
    pin(HERE / 'AlgaDoc-calibration.py')
    for name in ['archive.py', 'fresh.py', 'insitu.py']:
        pin(DATA.parent / name)


def satellite_data():
    mod = glcd()[0]
    optics = olci()[2]
    published = set(read('GLCD-archive'))
    with zipfile.ZipFile(DATA / 'AlgaDoc-measurements.zip') as z:
        saved = {(k[5:], r[0], r[-1]): r[3] for k in z.namelist() if k.startswith('olci/')
                 for r in json.loads(z.read(k))}
    builds = defaultdict(set)
    for path in sorted((CACHE / 'olci/catalogue').glob('*.gz')):
        for item in json.loads(gzip.decompress(path.read_bytes())):
            url = item['assets']['chl-nn']['href']
            builds[item['id']].add(url.split('.SEN3')[0].split('/')[-1][-12:])
    for version in ('v2','v3'):
        obj = document(FIELD / f'AlgaDoc-{version}-pair-audit.json')
        urls = [r['url'] for r in obj['inputs'] if r['url'].endswith('/chl_nn.nc')]
        for url in urls:
            key = url.split('.SEN3')[0].split('/')[-1]
            platform, rest = key.split('_OL_2_WFR____')
            parts = rest.split('_')
            scene = platform + '_OL_2_WFR_' + '_'.join(parts[:2] + parts[3:7])
            builds[scene].add(key[-12:])
    packaged_mod = zipfile.ZipFile(DATA / 'AlgaDoc-GLCD.zip')
    @lru_cache(None)
    def by_lake(i):
        lookup = defaultdict(list)
        for d, value in load(archive(), i)[:, :2]:
            lookup[iso(d)].append((CCI, value, 'package', ''))
        if i in mod:
            pin(CACHE / 'modis' / f'{i}.npz')
            packaged = {}
            if i in published:
                data = np.frombuffer(packaged_mod.read(i), '<f4').reshape(3,-1).T
                packaged = {d:v for d,v,_ in data}
            for d, _, _, value, _ in mod[i]:
                same = d in packaged and packaged[d] == np.float32(value)
                lookup[iso(d)].append((MOD, value, 'package' if same else 'local_cache', ''))
        for d, (scene, row) in optics.get(i, {}).items():
            if row[1] >= max(3, .25 * row[2]) and .01 <= row[3] <= 300:
                tag = 'package' if saved.get((i, iso(d), scene)) == row[3] else 'local_cache'
                code = next(iter(builds[scene])) if len(builds[scene]) == 1 else 'unverified'
                version = f'{OLCI} {scene[:3]} {code}'
                lookup[iso(d)].append((version, row[3], tag, scene))
        return lookup
    metadata[MOD].update(cache_lakes=len(mod), package_lakes=len(published))
    return by_lake


def record(i, source, station, method, depth, date, value, x, y, position, ref, known=''):
    assert str(dt.date.fromisoformat(date)) == date and 0 < value < math.inf
    assert -180 <= float(x) <= 180 and -90 <= float(y) <= 90
    counts[source]['eligible_field_rows'] += 1
    field_dates[source].add((i, date))
    for product, sat, origin, scene in satellite(i).get(date, []):
        assert math.isfinite(sat) and sat >= 0
        if scene:
            assert scene.split('_')[4][:8] == date.replace('-', '')
            candidates = [CACHE / 'olci' / d / date[:4] / (scene + '.json')
                          for d in ('observations','supplement')]
            saved = [document(p) for p in candidates if p.exists()]
            assert any(v['scene']==scene and v['date']==date and i in v['values']
                       and v['values'][i][2]==sat for v in saved)
        pairs.append(dict(lake=i, product=product, source=source, station=station, method=method,
                          depth=depth, date=date, field_ug_L=value, satellite_mg_m3=float(sat),
                          lon=x, lat=y, position=position, ref=ref, scene=scene, origin=origin,
                          known_by_utc=known, offset_min='', distance_m='', flags=''))


def field_v3():
    folder = FIELD / 'AlgaDoc-v3'
    manifest = document(folder / 'AlgaDoc-audit.json')
    def rows(name):
        p = pin(folder / ('AlgaDoc-' + name))
        assert inputs[str(p.relative_to(ROOT))] == manifest['sha256'][name]
        with gzip.open(p, 'rt', encoding='utf-8-sig') as f:
            return {r['id']:r for r in csv.DictReader(f) if r['metric'] == 'chlorophyll'}
    source = rows('field.csv.gz')
    event = rows('event-coordinates.csv.gz')
    with dataset('field-samples') as z:
        used = {r['id']:r for i in z.namelist() for r in json.loads(z.read(i))
                if r['metric'] == 'chlorophyll'}
    assert source.keys() <= used.keys()
    counts['field_import']['chlorophyll_all'] = len(used)
    counts['field_import']['ancillary_missing_depth'] = sum(not r['depth_top_m']
        for k,r in used.items() if k not in source)
    assert counts['field_import']['ancillary_missing_depth'] == len(used) - len(source)
    for k, r in source.items():
        assert all(r[c] == used[k][c] for c in ('hylak_id','date','unit','value','method','station'))
    for k, r in event.items():
        assert all(r[c] == source[k][c] for c in ('hylak_id','date','unit','value','method','station'))
        source[k] = r
    n = counts['field_v3']
    n['chlorophyll'] = len(source)
    n['event_coordinates'] = len(event)
    for r in source.values():
        assert r['spatial_status'] == 'within' and r['unit'] in ('µg/L','mg/m³')
        if r['station_kind'] == 'station_center_only':
            n['centre_only'] += 1
            continue
        lo = r['depth_top_m']
        hi = r['depth_bottom_m'] or lo
        if not lo or not 0 <= float(lo) <= float(hi) <= 2:
            n['depth'] += 1
            continue
        if r['flag'] not in ('0','unflagged','all_0','0;crosschecked_10434391') or float(r['value']) <= 0:
            n['flag_or_value'] += 1
            continue
        name = dict(Finland='VESLA', China='Zhai', Switzerland='LeXPLORE').get(r['country'])
        if not name or not r['method'] or r['method'] == 'not reported':
            n['method_or_source'] += 1
            continue
        known = dt.datetime.fromisoformat(r['observed_by_utc'])
        assert known.tzinfo and known.date() >= dt.date.fromisoformat(r['date'])
        record(r['hylak_id'],name,r['station'],r['method'],f"{r['sampling']} {lo}-{hi} m",
               r['date'],float(r['value']),r['lon'],r['lat'],r['station_kind']+' radius_m='+r['radius_m'],
               r['id'],r['observed_by_utc'])
    return source


def points(source):
    used = set()
    pixels = set()
    for version in ('v2', 'v3'):
        root = FIELD / f'AlgaDoc-{version}'
        info = document(Path(str(root) + '-pair-audit.json'))
        file = pin(Path(str(root) + '-pairs.csv'))
        expected = info['sha256']['pairs'] if version == 'v2' else info['outputs'][file.name]
        assert inputs[str(file.relative_to(ROOT))] == expected
        with file.open() as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == info['selected']
        for q in rows:
            p = source[q['id']]
            assert q['id'] not in used
            key = q['scene'], q['pixel_row'], q['pixel_col']
            assert key not in pixels
            used.add(q['id'])
            pixels.add(key)
            assert all(q[k] == p[k] for k in ('station','lat','lon','method','date','hylak_id'))
            assert q['selected'] == q['passes_qa'] == q['center_inside'] == q['center_valid'] == '1'
            assert float(q['center_distance_m']) <= 220 and int(q['usable_3x3']) >= 5
            assert float(q['cv_3x3']) <= .2 and float(q['field_ug_L']) == float(p['value'])
            assert float(q['pixel_mg_m3']) > 0 and p['unit'] in ('µg/L','mg/m³')
            field_time = dt.datetime.fromisoformat(p['date']+'T'+p['time_local'])
            transit = dt.datetime.fromisoformat(q['overpass_utc'])
            minutes = (field_time - transit).total_seconds()/60
            assert abs(minutes) <= 180 and abs(minutes-float(q['offset_minutes'])) < .001
            assert dt.datetime.fromisoformat(q['pair_observed_by_utc']) >= dt.datetime.fromisoformat(p['observed_by_utc'])
            token = q['scene'].split('_')[4]
            assert any(token in x['url'] and 'MAR_O_NT_003.SEN3/chl_nn.nc' in x['url'] for x in info['inputs'])
            pairs.append(dict(lake=q['hylak_id'], product=POINT+' '+q['scene'][:3], source='Zhai' if version=='v2' else 'LeXPLORE',
                              station=q['station'],method=q['method'],depth=q['depth_top_m']+'-'+q['depth_bottom_m']+' m',
                              date=q['date'],field_ug_L=float(q['field_ug_L']),satellite_mg_m3=float(q['pixel_mg_m3']),
                              lon=q['lon'],lat=q['lat'],position=q['station_kind'],ref=q['id'],scene=q['scene'],
                              origin='AlgaDoc-field '+version,known_by_utc=q['pair_observed_by_utc'],
                              offset_min=q['offset_minutes'],distance_m=q['center_distance_m'],flags=q['wqsf_center']))

def other_sources(shore):
    with dataset('surveys') as z:
        counts['surveys'] = Counter(r[-1] for k in z.namelist() for r in json.loads(z.read(k)))
    with dataset('GFQA') as z:
        sites = json.loads(z.read('sources.json'))
        for j,r in enumerate(csv.DictReader(io.TextIOWrapper(z.open('Chl-a.csv'))),2):
            n = counts['GEMS']
            n['rows'] += 1
            i, _, _, _, _, x, y = sites[r['id']]
            if not i:
                n['unlinked'] += 1
                continue
            if r['quality'] not in ('Good','Fair') or r['integrated'] or not r['depth_m']:
                n['quality_integration_or_depth'] += 1
                continue
            v = 1000 * float(r['value'])
            if v <= 0 or not 0 <= float(r['depth_m']) <= 2:
                n['depth_or_value'] += 1
                continue
            assert r['method'] == '0'
            record(i,'GEMS',r['id'],'0 undefined',r['depth_m']+' m',r['date'],v,x,y,
                   'station','Chl-a.csv line '+str(j))
    with dataset('stations') as z:
        sites = json.loads(z.read('locations'))
        for name in z.namelist():
            if not name.startswith('chlorophyll/'):
                continue
            i = name.split('/')[1]
            for d,station,v,unit,z0,du,method,ref,fraction,*_ in json.loads(z.read(name)):
                n = counts['WQP']
                n['rows'] += 1
                assert unit in ('ug/l','ug/L','mg/m3')
                if not z0 or du not in ('ft','m','cm','meters'):
                    n['depth_unit_or_depth'] += 1
                    continue
                depth = float(z0)*dict(ft=.3048,m=1,cm=.01,meters=1)[du]
                if not 0 <= depth <= 2 or not method or v <= 0:
                    n['depth_method_or_value'] += 1
                    continue
                lake,_,y,x,datum = sites[station]
                assert lake == i and datum in ('WGS84','NAD83')
                record(i,'WQP',station,method+' / '+(fraction or 'unspecified fraction'),
                       f'activity {depth:g} m',d,v,x,y,'station '+datum,ref)
    # The abbreviated project rows omit status, method authority and qualifiers.
    matched = {p['ref']: p for p in pairs if p['source']=='WQP'}
    seen = set()
    with zipfile.ZipFile(pin(CACHE/'wqp/chlorophyll.zip')) as z:
        with z.open(z.namelist()[0]) as f:
            for r in csv.DictReader(io.TextIOWrapper(f,encoding='utf-8-sig',errors='replace')):
                ref = r['ActivityIdentifier']
                if ref not in matched:
                    continue
                p = matched[ref]
                assert r['ActivityStartDate']==p['date'] and r['MonitoringLocationIdentifier']==p['station']
                assert r['ResultValueTypeName']=='Actual' and r['ResultStatusIdentifier']=='Final'
                assert not r['MeasureQualifierCode'] and not r['ResultDetectionConditionText']
                assert r['CharacteristicName']=='Chlorophyll a' and r['ResultAnalyticalMethod/MethodIdentifierContext']=='APHA'
                assert float(r['ResultMeasureValue'])==p['field_ug_L']
                assert r['ResultMeasure/MeasureUnitCode'] in ('ug/L','ug/l','mg/m3')
                assert ref not in seen
                seen.add(ref)
    assert seen==matched.keys()
    # The stored NLA dictionary omits the analyte-specific units. Check the raw table.
    link = {uid:i for i,v in read('insitu').items() for uid in v.get('nla',[])}
    with pin(CACHE / 'nla22_waterchem_wide.csv').open(encoding='latin1') as f:
        for r in csv.DictReader(f):
            i = link.get(r['UID'])
            if not i or r['CHLA_RESULT_UNITS'] != 'ug/L' or r['CHLA_QA_FLAG'] or r['CHLA_NARS_FLAG']:
                continue
            if not r['CHLA_RESULT'] or float(r['CHLA_RESULT']) < float(r['CHLA_RL'] or 0):
                continue
            n = counts['NLA']
            n['unflagged_linked'] += 1
            d = dt.datetime.strptime(r['DATE_COL'],'%m/%d/%Y').date().isoformat()
            if satellite(i).get(d):
                n['overlap_excluded_depth_unknown'] += 1
    # Check every actual satellite match independently of the event-coordinate archive.
    for p in pairs:
        if p['source'] in ('WQP','GEMS'):
            assert shore.lake(float(p['lon']),float(p['lat'])) == p['lake'], p['ref']


def noaa(shore):
    with tarfile.open(pin(CACHE / 'erie.tar.gz')) as z:
        fp = next(k for k in z.getnames() if '/1-data/' in k and k.endswith('master_coordinates.csv'))
        sites = {r[0]:(float(r[2]),float(r[1])) for r in
                 csv.reader(io.TextIOWrapper(z.extractfile(fp))) if r[0].startswith('WE')}
    with tarfile.open(pin(CACHE / 'stone.tar.gz')) as z:
        fp = next(k for k in z.getnames() if k.endswith('May2025metadata.csv'))
        row = next(r for r in csv.reader(io.TextIOWrapper(z.extractfile(fp),encoding='latin1'))
                   if r[0]=='Chlorophyll (µg/L)')
        assert 'Chlorophyll a' in row[1] and 'Dimethyl Sulfoxide' in row[2]
    metadata['NOAA'] = dict(GLERL='0187718 v2.2', Stone='0276941 v2.2', result_publication_time=None)
    for src in ('GLERL','Stone'):
        rows = read(src)
        n = counts[src]
        assert rows[0][23 if src=='GLERL' else 14].endswith('(µg/L)')
        for j,r in enumerate(rows[1:],2):
            n['rows'] += 1
            try:
                v = float(r[23 if src=='GLERL' else 14])
                x,y = float(r[7]),float(r[6])
                if not math.isfinite(v) or v <= 0:
                    raise ValueError
            except ValueError:
                n['value_or_coordinates'] += 1
                continue
            if src == 'GLERL':
                name, d = r[1], r[0]
                if r[4]!='Surface' or not r[3] or not 0 <= float(r[3]) <= 2 or name not in sites:
                    n['depth_or_unknown_station'] += 1
                    continue
                if coordinate_distance(x,y,*sites[name]) > 1000:
                    n['over_1km_from_master'] += 1
                    continue
                depth, method = f'{float(r[3]):g} m','extracted chlorophyll a'
            else:
                name, d = r[5].strip(), r[3]
                sample = r[11].strip()
                if not name or 'lab' in name.lower() or not sample.lower().startswith(('0-2 meter ','0-2m ','1 meter ','1m ')):
                    n['depth_or_unknown_station'] += 1
                    continue
                name += f' ({x},{y})'
                depth, method = ('0-2 m' if sample.startswith('0-2') else '1 m'),sample+' / GFF DMSO'
            if shore.lake(x,y) != '9':
                n['outside_Erie_or_shore'] += 1
                continue
            record('9',src,name,method,depth,d,v,x,y,'GPS or reported coordinates',f'{src} row {j}')


def group(series, fields):
    result = defaultdict(list)
    for row in series:
        result[tuple(row[k] for k in fields)].append(row)
    return result


def daily(rows):
    data = []
    for (date,), obs in sorted(group(rows,['date']).items()):
        values = {r['satellite_mg_m3'] for r in obs}
        assert len(values) == 1
        data.append((date, values.pop(), median(r['field_ug_L'] for r in obs)))
    return data


def quantitative(rows):
    diff = [r['satellite_mg_m3'] - r['field_ug_L'] for r in rows]
    by_day = defaultdict(list)
    for p,e in zip(rows,diff):
        by_day[p['lake'],p['date']].append(e)
    return dict(rows=len(rows), lake_days=len(by_day), lakes=len(set(p['lake'] for p in rows)),
                station_days=len(set((p['lake'],p['station'],p['date']) for p in rows)),
                max_days_in_one_series=max(len(daily(v)) for v in group(rows,SERIES).values()),
                first=min(p['date'] for p in rows), last=max(p['date'] for p in rows),
                row_mae=round(float(np.mean(np.abs(diff))),5), bias_satellite_minus_field=round(float(np.mean(diff)),5),
                mae_equal_lake_day=round(float(np.mean([np.mean(np.abs(v)) for v in by_day.values()])),5))


def local_test(series):
    train = [r for r in series if r[0] < CUT]
    test = [r for r in series if r[0] >= CUT]
    out = dict(fit=len(train), test=len(test), enough_dates=len(train)>=12 and len(test)>=6)
    if not out['enough_dates']:
        return out
    assert train[-1][0] < CUT <= test[0][0] and len(series) == len(set(d for d,x,y in series))
    shift = median(math.log((y+.1)/(x+.1)) for d,x,y in train)
    constant = median(y for d,x,y in train)
    ds,x,y = zip(*test)
    x,y = np.asarray(x), np.asarray(y)
    adjusted = np.maximum(0, (x+.1)*math.exp(shift)-.1)
    rho = float(spearmanr(x,y).statistic) if min(np.ptp(x),np.ptp(y))>0 else None
    err = np.abs(y-adjusted)
    raw = np.abs(y-x)
    base = np.abs(y-constant)
    by_year = {}
    for year in sorted(set(d[:4] for d in ds)):
        idx = np.array([d.startswith(year) for d in ds])
        by_year[year] = [int(idx.sum()), *[round(float(z[idx].mean()),5) for z in (err,raw,base)]]
    # Influence diagnostic only. Neither weights nor the date split change.
    retained = 0
    for j in range(len(y)):
        k = np.arange(len(y)) != j
        rank = spearmanr(x[k],y[k]).statistic if min(np.ptp(x[k]),np.ptp(y[k]))>0 else 0
        retained += int(rank >= .4 and err[k].mean()<min(raw[k].mean(),base[k].mean()))
    return dict(**out,fit_start=train[0][0],fit_end=train[-1][0],test_start=ds[0],test_end=ds[-1],
                retained_if_one_test_date_omitted=retained,
                error_adjusted=round(float(err.mean()),5),error_raw=round(float(raw.mean()),5),
                error_median=round(float(base.mean()),5),rho=round(rho,5) if rho is not None else None,
                retrospective_screen=bool((rho or 0)>=.4 and err.mean()<min(base.mean(),raw.mean())),
                by_year_n_adjusted_raw_median=by_year)

def audit():
    global satellite
    provenance()
    satellite = satellite_data()
    shore = Shore()
    source = field_v3()
    points(source)
    other_sources(shore)
    noaa(shore)
    for src,dates in field_dates.items():
        counts[src]['qualifying_lake_days'] = len(dates)
        counts[src]['qualifying_lakes'] = len(set(i for i,d in dates))
    results = []
    for (src,product),rows in sorted(group(pairs,('source','product')).items()):
        results.append(dict(source=src,product=product,**quantitative(rows)))
    all_series = []
    for key,v in sorted(group(pairs,SERIES).items()):
        item = dict(zip(SERIES,key))
        data = daily(v)
        item.update(dates=len(data),first=data[0][0],last=data[-1][0],dates_to_18=max(0,18-len(data)),
                    mae_raw=round(float(np.mean([abs(x-y) for d,x,y in data])),5))
        if item['source'] in ('GLERL','Stone') and item['product']==CCI:
            item.update(local_test(data))
        all_series.append(item)
    gems = read('GEMS-audit')
    legacy = []
    for i,product,sid,report in gems['passed']:
        selected = [r for r in pairs if r['source']=='GEMS' and r['lake']==i and r['station']==sid and r['product']==CCI]
        assert product=='cci' and len(daily(selected))==report['n']
        legacy.append(dict(lake=i,station=sid,test_days=report['test'],fit_end=report['fit_end'],
                           first_test=report['test_start'],last_test=report['end'],method=selected[0]['method'],
                           depth_counts=Counter(r['depth'] for r in selected)))
    pixels = [p for p in pairs if p['product'].startswith(POINT)]
    details = [dict(lake=i,date=d,**{k:v for k,v in quantitative(rows).items() if k in
                     ('rows','row_mae','bias_satellite_minus_field')},
                     flags_land=sum('LAND' in p['flags'].split('|') for p in rows),
                     flags_inland=sum('INLAND_WATER' in p['flags'].split('|') for p in rows))
               for (i,d),rows in sorted(group(pixels,('lake','date')).items())]
    recent = [r for r in pairs if r['date']>='2023-01-01']
    def coverage(rows):
        return dict(matches=len(rows),distinct_field_refs=len({(r['source'],r['ref']) for r in rows}),
                    lakes=len({r['lake'] for r in rows}),lake_days=len({(r['lake'],r['date']) for r in rows}),
                    dates=len({r['date'] for r in rows}),last=max((r['date'] for r in rows),default=None),
                    maximum_support=max((len(daily(v)) for v in group(rows,SERIES).values()),default=0))
    support = dict(all=coverage(recent),point=coverage([p for p in recent if p['product'].startswith(POINT)]),
                   daily_lake=coverage([p for p in recent if not p['product'].startswith(POINT)]),
                   by_year={str(y):coverage([p for p in recent if p['date'].startswith(str(y))])
                            for y in range(2023, int(read('support')['issued'][:4])+1)},
                   by_origin={k:coverage(v) for (k,),v in group(recent,['origin']).items()})
    return dict(metadata=metadata, counts=counts, comparisons=results, pixel_audits=details,
                since_2023=support,
                previous_GEMS_cci_passes=legacy, deployed_new=0,
                date_split= CUT, chronological_checks=[v.copy() for v in all_series if v.get('enough_dates')],
                input_sha256=inputs), all_series


def output(rows, keys):
    f = io.StringIO()
    writer = csv.DictWriter(f, fieldnames=keys,lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return f.getvalue().encode()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write',action='store_true',help='Replace this directory’s diagnostic outputs only.')
    args = parser.parse_args()
    report,series = audit()
    for v in series:
        v.pop('by_year_n_adjusted_raw_median',None)
    files = {
        'AlgaDoc-MIT.txt': (FIELD / 'AlgaDoc-v3/AlgaDoc-MIT.txt').read_bytes(),
        'AlgaDoc-comparisons.csv':output(sorted(pairs,key=lambda r:tuple(r[c] for c in (*SERIES,'date','ref'))),list(pairs[0])),
        'AlgaDoc-series.csv':output(series,list(dict.fromkeys(c for r in series for c in r))),
    }
    report['sha256'] = {k:hashlib.sha256(data).hexdigest() for k,data in files.items()}
    files['AlgaDoc-audit.json'] = (json.dumps(report,ensure_ascii=False,allow_nan=False,indent=2,sort_keys=True)+'\n').encode()
    for name,data in files.items():
        path = HERE / name
        if args.write:
            path.write_bytes(data)
        elif not path.exists() or path.read_bytes()!=data:
            raise SystemExit(f'Inputs or results changed. Review then rerun with --write: {name}')
    print('Pairs',len(pairs),'series',len(series),'local tests',len(report['chronological_checks']),
          'screened',sum(v['retrospective_screen'] for v in report['chronological_checks']))
