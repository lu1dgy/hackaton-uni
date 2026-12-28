"""AlgaDoc chemical samples and water exchange. Context only, never training labels."""
from collections import defaultdict
import datetime as dt, gzip, hashlib, json, math, runpy, zipfile
from .archive import DATA
from .spatial import utc

TASKS=DATA.parents[2]/'tasks'
CHEM=TASKS/'AlgaDoc-field'/'AlgaDoc-chemistry'
FLOW=TASKS/'AlgaDoc-exchange'
COLUMNS='date station sample_time depth_top_m depth_bottom_m sample_kind analyte qualifier value reported_bound unit source method source_row id coordinate_role filtration pretreatment ec_temperature_c time_basis flag source_file'.split()


def save(path,raw):
    tmp=path.with_suffix('.tmp')
    tmp.write_bytes(raw)
    tmp.replace(path)


def encode(obj):
    return json.dumps(obj,allow_nan=False,ensure_ascii=False,separators=(',',':'),sort_keys=True).encode()


def run():
    api=runpy.run_path(str(CHEM/'AlgaDoc-import.py'))
    root=CHEM/'AlgaDoc-release'
    manifest=json.loads((root/'AlgaDoc-audit.json').read_bytes())
    sources={}
    chem=defaultdict(list)
    seen=set()
    for r in api['samples'](history=True,root=root,include_bounds=True):
        assert r['id'] not in seen and r['coordinate_role'] in ('station_center_only','profile_station')
        seen.add(r['id'])
        assert dt.date.fromisoformat(r['date'])<=utc() and r['date']>='2023-01-01'
        assert r['qualifier']in ('eq','lt') and bool(r['value'])==(r['qualifier']=='eq') and bool(r['reported_bound'])==(r['qualifier']=='lt')
        assert math.isfinite(float(r['value'] or r['reported_bound'])) and float(r['value'] or r['reported_bound'])>=0
        credit=dict(url=r['source_url'],license=r['license'])
        assert r['source_url'].startswith('https://') and sources.setdefault(r['source'],credit)==credit
        chem[r['hylak_id']].append(r)
    assert len(seen)==manifest['linked']['rows']
    lib=runpy.run_path(str(FLOW/'AlgaDoc-exchange.py'))
    bundle,raw=lib['load_inputs'](lib['INPUTS'])
    hydro=lib['check_hydro_pages'](bundle,raw)
    packed,audit=lib['build']()
    assert lib['encode'](packed)==gzip.decompress(lib['RESULT'].read_bytes())
    assert lib['encode'](audit,True)==lib['AUDIT'].read_bytes().rstrip()
    exchange={str(i):data for i,data in packed.items()}
    published={}
    archive=DATA/'AlgaDoc-water-context.zip'
    tmp=archive.with_suffix('.tmp')
    with zipfile.ZipFile(tmp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for i in sorted(set(exchange)|set(chem),key=int):
            rows=chem.get(i,[])
            entry={}
            item=exchange.get(i)
            flows=item.get('records',[])if item else []
            if item:
                entry['exchange']={k:v for k,v in item.items()if k!='records'}
                entry['exchange']['period']='1971–2000'
                entry['exchange']['records']=[]
                for q in flows:
                    days=[r[0] for r in q['series']]
                    assert days==sorted(set(days)) and days[-1]<=str(utc()) and q['url'].startswith('https://')
                    meta={k:v for k,v in q.items() if k!='series'}
                    entry['exchange']['records'].append(dict(**meta,n=len(days),first=days[0],latest=q['series'][-1]))
            if rows:
                origin=rows[0]
                lat,lon=float(origin['lat']),float(origin['lon'])
                assert -90<=lat<=90 and -180<=lon<=180
                info=hydro.get(int(i),{})
                name=(info.get('Lake_name') or '').strip() or (origin['waterbody'] or '').strip()
                if not name or name.isnumeric():name='Lake '+i
                entry['location']=dict(lat=lat,lon=lon,name=name,country=origin['country'],role=origin['coordinate_role'])
                groups=defaultdict(list)
                for r in rows:groups[r['analyte']].append(r)
                summary={}
                for analyte,values in groups.items():
                    assert len({r['unit']for r in values})==1
                    summary[analyte]=dict(n=len(values),bounds=sum(r['qualifier']=='lt'for r in values),
                        unit=values[0]['unit'],start=values[0]['date'],end=values[-1]['date'])
                entry['chemistry']=dict(n=len(rows),start=rows[0]['date'],end=rows[-1]['date'],
                    stations=len({r['station'] for r in rows}),bounds=sum(r['qualifier']=='lt'for r in rows),
                    analytes=summary,sources={k:sources[k]for k in {r['source'] for r in rows}},
                    station_only=all(r['coordinate_role']=='station_center_only' for r in rows))
            published[i]=entry
            if rows or flows:
                obj=dict(columns=COLUMNS,observations=[[r[k] for k in COLUMNS]for r in rows],flows=flows)
                z.writestr(zipfile.ZipInfo(i),encode(obj),compress_type=zipfile.ZIP_DEFLATED,compresslevel=6)
    tmp.replace(archive)
    save(DATA/'AlgaDoc-water-context.json.gz',gzip.compress(encode(published),mtime=0))
    brief=dict(chemistry=manifest['linked'],by_country=manifest['by_country'],sources=sources,
        qualifiers={'lt':'Below the reported limit. No concentration substituted.','eq':'Reported numeric value.'},
        chemistry_sha256=manifest['sha256']['AlgaDoc-chemistry.csv.gz'],exchange_ids=len(exchange),
        exchange_estimates=sum(r['status']=='estimated'for r in exchange.values()),exchange_period='1971–2000',
        exchange_source='HydroLAKES v1.0, Messager et al. 2016, WaterGAP model. CC BY 4.0.',
        exchange_doi='https://doi.org/10.1038/ncomms13603',dated_exchange_values=audit['n_values'],
        dated_exchange_sites=sum(bool(r['records']) for r in exchange.values()),
        dates='Sampling and reporting dates are different. No historical delivery time is assumed.',
        model_input=False,archive_sha256=hashlib.sha256(archive.read_bytes()).hexdigest())
    save(DATA/'AlgaDoc-water-audit.json',encode(brief))
    print('Water context',len(chem),len(seen),len(exchange),brief['dated_exchange_sites'],brief['dated_exchange_values'])


if __name__=='__main__':run()
