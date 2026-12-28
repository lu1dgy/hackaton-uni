"""Independent AlgaDoc checks. The standard check uses project files only. --raw verifies the source caches."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import date, datetime, time
from decimal import Decimal
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import runpy
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1]/'modules/outlook/data'


def check(ok, name):
    if not ok:
        raise ValueError(name)


def edge_cases():
    code = runpy.run_path(str(HERE/'AlgaDoc-mixing.py'))
    pair = code['pair']
    a, b = (1., 9., 'a'), (9., 10., 'b')
    for bad in ([a], [a, a], [a, (1., 8., 'b')], [a, (3., 8., 'a')],
                [a, (1.5, 8., 'b')], [b, (10., 7., 'c')], [a, (8., float('nan'), 'b')]):
        check(pair(bad) is None, 'Accepted invalid synthetic profile')
    check(pair([b, a])['delta_c'] == -1, 'Lost sign or depth order')
    check(code['review_inversion']([a, (7., 16., 'b')]), 'Unflagged inversion')
    check(not code['review_inversion']([(1., 0.5, 'a'), (6., 3.5, 'b')]), 'Winter contrast rejected')


def vesla_index():
    observations = {}
    visits = defaultdict(list)
    with ZipFile(HERE/'AlgaDoc-VESLA.zip') as z:
        pages = json.loads(z.read('AlgaDoc-manifest.json'))
        for name, info in pages.items():
            raw = z.read(name)
            check(info['sha256'] == hashlib.sha256(raw).hexdigest(), name)
            part = json.loads(raw)
            check(len(part['value']) == info['rows'], name)
            if part.get('odata.nextLink'):
                check(part['odata.nextLink'] in {v['url'] for v in pages.values()}, 'Missing VESLA page')
            for item in part['value']:
                key = '/'.join(str(item[k]) for k in ('Sampling_id', 'Sample_Id', 'Determination_Id'))
                check(key not in observations, 'Repeated VESLA ID')
                observations[key] = item
                if item['SampleDepthLower_m'] is None:
                    visits[item['Sampling_id']].append(item)
    return observations, visits


def verify_field(r, lake, anchors, observations, visits, act):
    if r['source'] == 'VESLA':
        top = anchors[r['ids'][0]]
        check(top['hylak_id'] == lake and top['station'] == r['station']
              and float(top['value']) == r['upper_c'] and top['station_kind'] == 'station'
              and top['sampling'] == 'depth' and top['spatial_status'] == 'within', 'VESLA shallow anchor')
        v = visits[r['visit']]
        depths = [float(x['SampleDepthUpper_m']) for x in v]
        check(len(v) == len(set(depths)) == r['depths'] and (min(depths),max(depths))
              == (r['upper_m'],r['lower_m']), 'VESLA depth count or range')
        for k, layer in zip(r['ids'], ('upper','lower')):
            original = observations[k]
            check(original['Time'] == r['date']+'T'+r['time_local']+r['tz']
                  and 'VESLA:'+str(original['Site_Id']) == r['station']
                  and original['Sampling_id'] == r['visit'] and original['Determination_Id'] == 383
                  and original['Flag'] is None and original['SampleDepthLower_m'] is None
                  and original['Unit'] == '°C' and original['AnalyteCode'] == 'TEMP'
                  and original['Value'] == r[layer+'_c']
                  and float(original['SampleDepthUpper_m']) == r[layer+'_m']
                  and float(original['Site_Wide']['CoordEUREFFIN_WGS84_Lat']) == float(top['lat']) == r['lat']
                  and float(original['Site_Wide']['CoordEUREFFIN_WGS84_Long']) == float(top['lon']) == r['lon'],
                  'VESLA primary source mismatch '+k)
    elif r['source'] == 'ACT':
        for k, layer in zip(r['ids'], ('upper','lower')):
            a = anchors[k]
            check(a['hylak_id'] == lake and a['station'] == r['station'] and a['date'] == r['date']
                  and (float(a['lat']),float(a['lon'])) == (r['lat'],r['lon'])
                  and a['time_local'] == r['time_local'] and a['unit']=='°C' and a['metric']=='temperature'
                  and a['sampling']=='depth' and a['depth_bottom_m']=='' and a['method']==r['method']
                  and float(a['depth_top_m'])==r[layer+'_m'] and float(a['value'])==r[layer+'_c'],
                  'ACT station mismatch '+k)
            if act:
                row = act[int(a['source_record'])-2]
                check('ACT:'+row['siteid'] == r['station'] and row['variable']=='Temperature'
                      and row['unit']=='°C' and row['date'][:19] == r['date']+'T'+r['time_local']
                      and float(row['value'])==r[layer+'_c'] and float(row['depth'])==r[layer+'_m'],
                      'ACT primary source mismatch '+k)
    else:
        raise ValueError('Unrecognized field source')


def verify_portal(wanted, cache, report):
    seen = Counter()
    names = {k for k in report['source_archives_sha256'] if k.startswith('temp-')}
    for name in sorted(names):
        path = cache/'research/wqp'/name
        check(hashlib.sha256(path.read_bytes()).hexdigest()==report['source_archives_sha256'][name], name)
        with ZipFile(path) as z:
            rows = csv.reader(io.TextIOWrapper(z.open('result.csv'), encoding='utf-8-sig'))
            header = next(rows)
            id_col = header.index('ActivityIdentifier')
            for line in rows:
                if line[id_col] not in wanted:
                    continue
                x = dict(zip(header,line))
                k = x['ActivityIdentifier']
                r, layer = wanted[k]
                check(x['MonitoringLocationIdentifier']==r['station']
                      and x['ActivityStartDate']==r['date'] and x['ActivityStartTime/Time']==r['time_local']
                      and x['ActivityStartTime/TimeZoneCode']==r['tz'] and x['ActivityMediaName']=='Water'
                      and x['CharacteristicName']=='Temperature, water' and x['ResultMeasure/MeasureUnitCode']=='deg C'
                      and x['ActivityDepthHeightMeasure/MeasureUnitCode']=='m'
                      and not x['ActivityTopDepthHeightMeasure/MeasureValue']
                      and not x['ActivityBottomDepthHeightMeasure/MeasureValue']
                      and not x['ResultDepthHeightMeasure/MeasureValue']
                      and (x['ActivityDepthAltitudeReferencePointText'] or 'unspecified')==r['depth_reference']
                      and x['ProjectIdentifier']==r['project'] and x['OrganizationFormalName']==r['organization']
                      and x['ResultAnalyticalMethod/MethodIdentifierContext']==r['method_context']
                      and x['ResultAnalyticalMethod/MethodName']==r['method_name']
                      and x['ResultValueTypeName']=='Actual' and x['ActivityTypeCode'].startswith('Field Msr/Obs')
                      and x['ResultStatusIdentifier'] in ('Final','Accepted','Validated')
                      and not x['MeasureQualifierCode'] and not x['ResultDetectionConditionText']
                      and x['ResultAnalyticalMethod/MethodIdentifier']==r['method']
                      and float(x['ResultMeasureValue'])==r[layer+'_c']
                      and float(x['ActivityDepthHeightMeasure/MeasureValue'])==r[layer+'_m'],
                      'WQP primary source mismatch '+k)
                seen[k]+=1
    check(seen == Counter(wanted.keys()), 'Multiple or missing WQP activities')


def geometry(cache, data, anchors):
    """Reopen the actual HydroLAKES polygons. Shapely is needed only for this optional check."""
    import shapely
    from shapely.affinity import scale
    sites = {r['station']:(i,r) for i, rows in data.items() for r in rows}
    wqp = {i for i, r in sites.values() if r['source']=='WQP'}
    shore = {}
    for path in (cache/'research/shore').glob('*.gz'):
        root = json.loads(gzip.decompress(path.read_bytes()))
        for feature in root['features']:
            lake = str(feature['attributes']['Hylak_id'])
            if lake in wqp:
                check(root['spatialReference']['wkid']==4326 and lake not in shore, lake)
                shore[lake] = feature['geometry']['rings']
    geometries = {}
    for site, (lake,r) in sites.items():
        filename = 'WQP' if r['source']=='WQP' else anchors[r['ids'][0]]['geometry_file']
        key = (filename, lake)
        if key not in geometries:
            if filename=='WQP':
                rings = shore[lake]
            else:
                check(Path(filename).name == filename, 'Invalid field file name')
                root = json.loads((cache/'parallel/AlgaDoc-field'/('AlgaDoc-'+filename)).read_bytes())
                check(root['spatialReference']['wkid']==4326 and not root.get('exceededTransferLimit'), filename)
                feature, = [f for f in root['features'] if str(f['attributes']['Hylak_id'])==lake]
                rings = feature['geometry']['rings']
            geometries[key] = [shapely.Polygon(ring) for ring in rings if len(ring)>=4]
        point = shapely.Point(r['lon'], r['lat'])
        polygons = geometries[key]
        check(sum(p.contains(point) for p in polygons)%2 == 1, 'Point outside polygon '+site)
        x_scale = 111000*math.cos(math.radians(abs(r['lat'])+0.01))
        limit = max(r.get('station_radius_m') or 0,15)
        for p in polygons:
            if p.boundary.distance(point)*x_scale <= limit:
                metric = scale(p.boundary, xfact=x_scale, yfact=110500, origin=point)
                check(metric.distance(point)>limit, 'Near shore '+site)
    print('Checked HydroLAKES membership and shoreline clearance:',len(sites),'stations')


def verify(cache, polygons):
    edge_cases()
    report = json.loads((HERE/'AlgaDoc-audit.json').read_bytes())
    payload = gzip.decompress((HERE/'AlgaDoc-contrasts.json.gz').read_bytes())
    check(hashlib.sha256(payload).hexdigest() == report['output_json_sha256'], 'Contrast checksum')
    data = json.loads(payload)
    with (DATA/'AlgaDoc-outlook.csv').open(encoding='utf-8-sig') as f:
        catalogue = {r['hydrolakes']: r['issue_UTC'] for r in csv.DictReader(f)}
    station_archive = json.loads((DATA/'AlgaDoc-stations.json').read_bytes())
    outside = sorted(set(data)-catalogue.keys())
    check(all('temperature' in station_archive.get(i,{}) for i in outside),
          'Missing both catalogue and station archive')
    issued = json.loads((DATA/'AlgaDoc-support.json').read_bytes())['issued']
    observations, visits = vesla_index()
    with ZipFile(DATA/'AlgaDoc-field-samples.zip') as z:
        anchors = {r['id'] if r['country']=='Australia' else r['source_record']: r
                   for lake in data if lake in z.namelist() for r in json.loads(z.read(lake))
                   if r['country'] in ('Finland','Australia') and r['metric']=='temperature'}
    with ZipFile(DATA/'AlgaDoc-stations.zip') as z:
        locations = json.loads(z.read('locations'))
        wqp = {item[7]: item for key in z.namelist() if key.startswith('temperature/')
               for item in json.loads(z.read(key))}
    act = None
    if cache:
        with (cache/'parallel/AlgaDoc-field/AlgaDoc-auact.csv').open(encoding='utf-8-sig') as f:
            act = list(csv.DictReader(f))
    events, ids, lake_days, coords, field_visits = set(), set(), set(), set(), set()
    wanted = {}
    for lake, rows in data.items():
        for r in rows:
            when = (r['date'], r['time_local'], r['tz'])
            event, coordinate = (r['station'], *when), (r['lat'], r['lon'], *when)
            check(event not in events and coordinate not in coords and len(set(r['ids']))==2
                  and not ids.intersection(r['ids']), 'Duplicate station/point/time or reused endpoint')
            check(date(2023,1,1) <= date.fromisoformat(r['date']) <= date.fromisoformat(catalogue.get(lake,issued))
                  and time.fromisoformat(r['time_local'])>time(0,1), 'Invalid date or placeholder time')
            check(0<=r['upper_m']<=1 and r['lower_m']-r['upper_m']>=1 and r['depths']>=2,
                  'Invalid point depths')
            check(Decimal(str(r['upper_c']))-Decimal(str(r['lower_c']))==Decimal(str(r['delta_c'])),
                  'Incorrect temperature difference')
            events.add(event)
            coords.add(coordinate)
            ids.update(r['ids'])
            lake_days.add((lake,r['date']))
            if r['source']=='WQP':
                link = locations[r['station']]
                check(link[0]==lake and link[2:]==[r['lat'],r['lon'],r['datum']], 'WQP placement')
                for key, layer in zip(r['ids'],('upper','lower')):
                    x = wqp[key]
                    check((x[0],x[9],x[10])==when and x[1]==r['station'] and x[3]=='deg C' and x[5]=='m'
                          and x[6]==r['method'] and float(x[4])==r[layer+'_m'] and x[2]==r[layer+'_c'],
                          'WQP archived measurement mismatch')
                    wanted[key]=(r,layer)
            else:
                if 'visit' in r:
                    check(r['visit'] not in field_visits, 'Reused Finnish visit')
                    field_visits.add(r['visit'])
                verify_field(r,lake,anchors,observations,visits,act)
    check(not ids.intersection(key for item in report['withheld'] for key in item['ids']),
          'Quarantined measurement reused')
    check((len(data),len(events),len(lake_days))==tuple(report['total'][k] for k in ('lakes','pairs','lake_days')),
          'Coverage summary mismatch')
    if cache:
        verify_portal(wanted,cache,report)
    if polygons:
        geometry(cache or Path.home()/'.cache/algadoc',data,anchors)
    print('Beyond the Outlook catalogue:',{i:len(data[i]) for i in outside})
    print('AlgaDoc verified',len(events),'pairs,',len(ids),'distinct endpoints,',len(lake_days),
          'lake-days,',len(data),'lakes,',len(report['withheld']),'withheld. Raw cache checked:',bool(cache))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw', nargs='?', type=Path, const=Path.home()/'.cache/algadoc',
                        help='Check the original WQP and ACT files in a restored or local cache')
    parser.add_argument('--geometry', action='store_true', help='Check lake polygons with Shapely')
    args=parser.parse_args()
    verify(args.raw,args.geometry)
