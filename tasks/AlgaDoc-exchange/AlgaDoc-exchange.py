"""Build and verify AlgaDoc's offline lake-exchange snapshot. Python 3.10+ standard library."""
import argparse
import calendar
from collections import Counter
import csv
from datetime import date, datetime, timedelta
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import re
from urllib.parse import parse_qs, urlparse
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
INPUTS = HERE / 'AlgaDoc-inputs.zip'
RESULT = HERE / 'AlgaDoc-exchange.json.gz'
AUDIT = HERE / 'AlgaDoc-audit.json'
HYDRO = 'https://services5.arcgis.com/caWDr9qv9f34KIAZ/arcgis/rest/services/HydroLAKES_Polygons/FeatureServer/0/query'
FIELDS = 'Hylak_id,Lake_name,Country,Lake_type,Grand_id,Lake_area,Vol_total,Vol_res,Vol_src,Dis_avg,Res_time'
ONS_URL = 'https://ons-aws-prod-opendata.s3.amazonaws.com/dataset/dados_hidrologicos_di/DADOS_HIDROLOGICOS_RES_2026.csv'
ONS_PAGE = 'https://dados.ons.org.br/dataset/dados-hidrologicos-res'
ONS_COLS = ['id_reservatorio','nom_reservatorio','nom_bacia','din_instante','val_vazaoafluente','val_vazaodefluente']
# Primary lake ID -> HydroLAKES name, GRanD ID, ONS code, ONS label and basin.
# Explicit crosswalk only. PNTIRM (combined reservoir) is deliberately absent.
BR = {
    75: ('Balbina Reservoir', 2363, 'AMUHBB', 'BALBINA', 'UATUMA'),
    76: ('Tucurui Reservoir', 2365, 'TOTUCU', 'TUCURUI', 'TOCANTINS'),
    77: ('Sobradinho Reservoir', 2516, 'SFSOBR', 'SOBRADINHO', 'SAO FRANCISCO'),
    80: ('Ilha Solteira Reservoir', 2390, 'PNISOL', 'I. SOLTEIRA', 'PARANA'),
    82: ('Itaipu', 2432, 'PNITAI', 'ITAIPU', 'PARANA'),
    915: ('Itaparica Reservoir', 2513, 'SFLGON', 'LUIZ GONZAGA', 'SAO FRANCISCO'),
    922: ('Serra da Mesa Reservoir', 2368, 'TOSMES', 'SERRA DA MESA', 'TOCANTINS'),
    928: ('Tres Marias Reservoir', 2375, 'SFTMAR', 'TRÊS MARIAS', 'SAO FRANCISCO'),
    931: ('Sao Simao Reservoir', 2380, 'PRSSIM', 'SÃO SIMÃO', 'PARANAIBA'),
    934: ('Agua Vermelha Reservoir', 2382, 'GRAGVL', 'A. VERMELHA', 'GRANDE'),
    942: ('Tres Irmaos Reservoir', 2391, 'TITIRM', 'TRÊS IRMÃOS', 'TIETE'),
    943: ('Furnas', 2392, 'GRFURN', 'FURNAS', 'GRANDE'),
    946: ('Promissao Reservoir', 2397, 'TIPROM', 'PROMISSÃO', 'TIETE'),
    953: ('Barra Bonita', 2414, 'TIBONI', 'B. BONITA', 'TIETE'),
}
# Site -> HydroLAKES ID, name, GRanD ID, expected station title, parameter, series and method.
US = {
    'amf': (775, 'American Falls', 411, 'American Falls Reservoir at American Falls, ID', 'id', 'inflow', 'operator_computed'),
    'csc': (8978, 'Lake Cascade', 370, 'Cascade Dam and Cascade Reservoir at Cascade, Idaho', 'id', 'inflow', 'operator_computed'),
    'csci': (8978, 'Lake Cascade', 370, 'North Fork Payette River at Cascade, Idaho', 'qd', 'outflow', 'gauge_daily'),
    'lrs': (9138, 'Clear Lake Reservoir', 119, 'Clear Lake Dam, CA', 'qd', 'outflow', 'gauge_daily'),
    'acho': (777, 'Upper Klamath Lake', 110, 'A Canal Headworks, Oregon', 'qj', 'irrigation_withdrawal', 'canal_daily_volume'),
}
PARAMS = {'id':'Computed Average Reservoir Inflow', 'qd':'Average Stream Discharge', 'qj':'Average Canal Discharge'}
BEGIN = date(2023, 1, 1)
CFS = 0.3048 ** 3


def require(test, detail):
    if not test:
        raise ValueError(detail)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj, pretty=False):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2 if pretty else None,
                      separators=None if pretty else (',', ':')).encode('utf-8')


def us_urls(site, end):
    param = US[site][4]
    base = 'https://www.usbr.gov/pn-bin/'
    annual = f'wyreport.pl?site={site}&parameter={param}&start=2023&end=2027&format=usgs-html'
    daily = (f'daily?station={site}&format=html&year=2023&month=1&day=1'
             f'&year={end.year}&month={end.month}&day={end.day}&pcode={param}')
    return {'usbr-'+site+'.html':base+annual, 'usbr-daily-'+site+'.html':base+daily}


def load_inputs(path):
    with ZipFile(path) as z:
        manifest = json.loads(z.read('AlgaDoc-manifest.json'))
        names = set(manifest['files'])
        require(len(z.namelist()) == len(set(z.namelist())) and
                set(z.namelist()) == {'AlgaDoc-'+n for n in names} | {'AlgaDoc-manifest.json'}, 'Snapshot contents')
        data = {}
        for name, info in manifest['files'].items():
            raw = z.read('AlgaDoc-'+name)
            require(sha(raw) == info['sha256'], 'Digest mismatch '+name)
            require(datetime.fromisoformat(info['accessed']).tzinfo is not None, 'Missing timezone')
            data[name] = raw
    return manifest, data


def check_hydro_pages(manifest, data):
    lakes = {}
    for name, raw in data.items():
        if not name.startswith('hydro-'):
            continue
        url = manifest['files'][name]['url']
        query = parse_qs(urlparse(url).query)
        require(url.split('?')[0] == HYDRO and query['outFields'] == [FIELDS] and
                query['returnGeometry'] == ['false'] and name == 'hydro-'+sha(url.encode())[:16]+'.json', name)
        ids = list(map(int, re.fullmatch(r'Hylak_id IN \(([\d,]+)\)', query['where'][0]).group(1).split(',')))
        doc = json.loads(raw)
        require(not doc.get('exceededTransferLimit') and not doc.get('error'), 'Truncated data')
        rows = doc['features']
        require([r['attributes']['Hylak_id'] for r in rows] == sorted(ids), 'HydroLAKES page '+name)
        for row in rows:
            a = row['attributes']
            key = a['Hylak_id']
            require(set(row) == {'attributes'} and set(a) == set(FIELDS.split(',')), 'Unexpected attributes')
            require(type(key) is int and key > 0 and key not in lakes, 'Duplicate or invalid lake ID')
            lakes[key] = a
    require(sorted(lakes) == manifest['ids'], 'ID scope')
    for key, country in manifest['extra_countries'].items():
        require(lakes[int(key)]['Country'] == country, 'Country mismatch for extra ID '+key)
    for key, row in BR.items():
        check_id(lakes[key], row[0], row[1], 'Brazil')
    for key, name, grand, *_ in US.values():
        check_id(lakes[key], name, grand, 'United States of America')
    return lakes


def check_id(a, name, grand, country):
    require((a['Lake_name'], a['Grand_id'], a['Country'], a['Lake_type']) ==
            (name, grand, country, 2), 'Unconfirmed identity '+name)


def estimate(a):
    q, t, v = a['Dis_avg'], a['Res_time'], a['Vol_total']
    require(all(type(x) in (int,float) and math.isfinite(x) for x in (v,q,t)) and v > 0, 'Invalid model value')
    require(a['Lake_type'] in (1,2,3) and a['Vol_src'] in (1,2,3), 'Invalid model code')
    if (q,t) == (-9999,-9999):
        status, q, t = 'missing_model_discharge', None, None
    elif (q,t) == (0,-1):
        status, t = 'zero_model_discharge', None
    else:
        require(q >= .001 and t >= .1, 'Inconsistent flow and residence time')
        # Reconcile independent display precision of the three published fields.
        low = max(.1, (v-.005) * 1e6 / 86400 / (q+.0005))
        high = max(.1, (v+.005) * 1e6 / 86400 / (q-.0005))
        require(low-.050001 <= t <= high+.050001, 'HydroLAKES V/Q '+str(a['Hylak_id']))
        status = 'estimated'
    return dict(lake_type=a['Lake_type'], volume_mcm=v, volume_source=a['Vol_src'],
                discharge_m3s=q, residence_days=t, status=status, records=[])


def number(value):
    require(re.fullmatch(r'-?[0-9]+(?:\.[0-9]+)?', value) is not None, 'Invalid flow '+value)
    parsed = float(value)
    require(math.isfinite(parsed), 'Non-finite flow')
    return parsed


def add_ons(data, end, output):
    table = csv.DictReader(io.StringIO(data['ons-2026.csv'].decode()), delimiter=';')
    require(table.fieldnames == ONS_COLS, 'ONS fields')
    index = {v[2]:k for k,v in BR.items()}
    require(len(index) == len(BR), 'Shared ONS code')
    readings = {k:{} for k in BR}
    for r in table:
        code = r['id_reservatorio'].strip()
        key = index[code]
        require((r['nom_reservatorio'].strip(),r['nom_bacia'].strip()) == BR[key][3:], 'ONS identity '+code)
        day = date.fromisoformat(r['din_instante'])
        require(day.year == 2026 and day <= end and day not in readings[key], 'Invalid or duplicate ONS day')
        readings[key][day] = r
    for key, days in readings.items():
        for kind, col in [('inflow','val_vazaoafluente'),('outflow','val_vazaodefluente')]:
            pairs = [[day.isoformat(),number(r[col])] for day,r in sorted(days.items()) if r[col].strip()]
            require(pairs and all(v >= 0 for _,v in pairs), 'Negative or missing ONS flow')
            output[key]['records'].append(dict(kind=kind, unit='m3/s', method='operator_reported',
                source='Operador Nacional do Sistema Elétrico (ONS)', url=ONS_PAGE, scope='reservoir',
                resolution='daily', parameter=col, source_id=BR[key][2], quality='revisable', series=pairs))


def us_water_years(raw, site, end):
    station, param = US[site][3:5]
    tables = re.findall(r'<table[^>]*>(.*?)</table>', raw.decode(), re.DOTALL)
    require(len(tables) == 5, 'USBR water years')
    result = {}
    for year, table in enumerate(tables, 2023):
        require(f'Station  {station}<br />{PARAMS[param]}, cfs<br />Report for Water Year {year}<' in table
                and 'Provisional Data' in table, 'USBR station, unit or year '+site)
        values = [re.findall(r'<td>([^<]*)</td>',r) for r in table.split('</tr>') if '<td>' in r]
        require(len(values) >= 32 and all(len(row) == 13 for row in values[:32]), 'USBR daily matrix')
        for j,(month, label) in enumerate(zip([10,11,12,*range(1,10)],values[0][1:]), 1):
            y = year-1 if month > 9 else year
            require(label == 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[month-1]+' '+str(y), label)
            for i,row in enumerate(values[1:32],1):
                require(row[0] == str(i), 'USBR day')
                if row[j] in ('---','-'):
                    continue
                day = date(y,month,i)
                if BEGIN <= day <= end:
                    require(day not in result, 'Duplicate water year day')
                    result[day] = number(row[j])
    return result


def us_daily(raw, site, end):
    doc = raw.decode()
    require('<th>'+site+'_'+US[site][4]+'</th>' in doc, 'USBR parameter')
    rows = re.findall(r'<tr><td>([^<]*)</td><td>([^<]*)</td></tr>',doc)
    require(len(rows) == (end-BEGIN).days+1, 'USBR calendar length')
    result = {}
    for n,(label,value) in enumerate(rows):
        day = BEGIN + timedelta(days=n)
        require(label == day.isoformat(), 'Date missing or repeated '+site)
        if value.strip():
            result[day] = number(value)
    return result


def add_us(data, end, output):
    audit = {}
    for site, (key, _, _, _, param, kind, method) in US.items():
        a,b = us_urls(site,end)
        reports = us_water_years(data[a], site, end)
        readings = us_daily(data[b], site, end)
        require(readings.keys() == reports.keys(), 'Conflicting USBR coverage '+site)
        rejected = Counter()
        mismatch = []
        series = []
        canal = param == 'qj'
        for day,value in sorted(readings.items()):
            if value != reports[day]:
                require(abs(value-reports[day]) <= .010001, 'USBR daily value mismatch')
                mismatch.append(day.isoformat())
                rejected['rounding_disagreement'] += 1
            elif canal and not 5 <= day.month <= 9:
                rejected['outside_selected_months'] += 1
            elif value < 0:
                rejected['negative'] += 1
            else:
                converted = round(value*CFS*86400) if canal else round(value*CFS,5)
                series.append([day.isoformat(), converted])
        require(series and len(series)+sum(rejected.values()) == len(readings), 'USBR accounting')
        if canal:
            require(len(series) == 612 and all(v > 0 for _,v in series), 'Expected four complete May–September seasons')
        audit[site] = dict(id=key, source_nonempty=len(readings), missing=(end-BEGIN).days+1-len(readings),
            accepted=len(series), excluded=dict(rejected), disagreement_dates=mismatch)
        scope = {'qj':'one_irrigation_canal','qd':'outlet_gauge','id':'computed_reservoir_inflow'}[param]
        output[key]['records'].append(dict(kind=kind, unit='m3' if canal else 'm3/s', method=method,
            source='US Bureau of Reclamation Hydromet', url=us_urls(site,end)[a], scope=scope,
            resolution='daily', parameter=param.upper(), source_id=site.upper(), quality='provisional', series=series))
    return audit


def build(path=INPUTS):
    manifest, data = load_inputs(path)
    end = date.fromisoformat(manifest['cutoff'])
    require(date(2026,10,1) <= end <= date(2026,12,31), 'Snapshot supports completed 2026 irrigation season')
    expected = {'ons-2026.csv': ONS_URL}
    for site in US:
        expected.update(us_urls(site, end))
    require({k:v['url'] for k,v in manifest['files'].items() if not k.startswith('hydro-')} == expected, 'Source URLs')
    lakes = check_hydro_pages(manifest, data)
    output = {key:estimate(lakes[key]) for key in sorted(lakes)}
    add_ons(data,end,output)
    audit_us = add_us(data,end,output)
    stats = {}
    for key, lake in output.items():
        for r in lake['records']:
            days = [x[0] for x in r['series']]
            require(days and days == sorted(set(days)) and days[-1] <= end.isoformat(), 'Unsorted series')
            require(all(v >= 0 and math.isfinite(v) for _,v in r['series']), 'Negative data')
            require((r['kind'] == 'irrigation_withdrawal') == (r['unit'] == 'm3'), 'Unexpected units')
            stats.setdefault(str(key),{})[r['kind']] = dict(n=len(days),method=r['method'],unit=r['unit'],
                first=days[0],last=days[-1],zeros=sum(v == 0 for _,v in r['series']))
    all_rows = list(output.values())
    methods = Counter()
    for lake in all_rows:
        for r in lake['records']:
            methods[r['method']] += len(r['series'])
    gauges = [key for key,item in output.items() if item['records']]
    audit = dict(schema=1, cutoff=end.isoformat(), n_ids=len(lakes), extra_ids=len(manifest['extra_countries']),
        source_countries=len({a['Country'] for a in lakes.values()}),
        by_lake_type=dict(Counter(a['Lake_type'] for a in lakes.values())),
        by_volume_source=dict(Counter(a['Vol_src'] for a in lakes.values())),
        by_status=dict(Counter(a['status'] for a in all_rows)),
        min_residence_0_1d=sum(a['residence_days']==.1 for a in all_rows),
        model_period='1971-2000', model='WaterGAP 2.2 naturalized via HydroLAKES 1.0',
        n_ids_with_dated_series=len(gauges), observations_by_method=dict(methods),
        series_countries=sorted({lakes[k]['Country'] for k in gauges}),
        n_series=sum(len(a['records']) for a in all_rows), n_values=sum(methods.values()),
        n_distinct_lake_dates=sum(len({d for r in a['records'] for d,_ in r['series']}) for a in all_rows),
        usbr_qa=audit_us, coverage=stats, inputs_sha256=sha(path.read_bytes()), json_sha256=sha(encode(output)))
    return output, audit


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--verify',action='store_true',help='Read and compare local snapshot without writing')
    args = p.parse_args()
    output, audit = build()
    raw = encode(output)
    if args.verify:
        require(gzip.decompress(RESULT.read_bytes()) == raw, 'Different AlgaDoc-exchange.json.gz payload')
        require(AUDIT.read_bytes() == encode(audit,True)+b'\n', 'Audit mismatch')
    else:
        RESULT.write_bytes(gzip.compress(raw, compresslevel=9, mtime=0))
        AUDIT.write_bytes(encode(audit,True)+b'\n')
    print(json.dumps({k:v for k,v in audit.items() if k not in ('coverage','usbr_qa')},ensure_ascii=False))


if __name__ == '__main__':
    main()
