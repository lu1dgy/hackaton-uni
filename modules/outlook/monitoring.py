"""French ARS and Ontario lake surveys. Keep censored results and sampling effort separate."""
from collections import Counter,defaultdict
from pathlib import Path
from functools import lru_cache
import csv,json,datetime as dt,hashlib,math,re,runpy,zipfile,requests,time,sys
from rasterio.warp import transform
from .archive import CACHE,DATA
from .field import save
from .spatial import HYDRO
ROOT=CACHE/'environment'
GEO=runpy.run_path(str(DATA.parents[2]/'tasks/AlgaDoc-field/AlgaDoc-geo.py'))
FR='https://www.data.gouv.fr/datasets/resultats-du-controle-sanitaire-des-eaux-de-baignade-naturelle-vis-a-vis-des-parametres-relatifs-aux-cyanobacteries-et-aux-cyanotoxines'
CA='https://data.ontario.ca/dataset/7c801867-1d50-4e9a-b658-363aa241426c'
CA_RAW='https://files.ontario.ca/moe_mapping/downloads/2Water/Lake_St_Clair_Water_Quality/Lake_St_Clair_Water_Quality_Data__2023-03-08.csv'
CENTERS='https://geo.api.gouv.fr/communes?fields=nom,code,centre&format=json&geometry=centre'
FR_FIELDS={'TEAU':('temperature','°C'),'TRANS':('secchi','m'),'CHLA':('chlorophyll','µg/L')}
TESTS={'ANTXA','MCTOAEL','SAXIT','CYSPPS'}
SOURCES={'France':['Ministère chargé de la santé · ARS',FR,'Licence Ouverte 2.0'],
         'Canada':['Ontario Ministry of the Environment, Conservation and Parks',CA,'Open Government Licence – Ontario']}
def download(name,url,net):
    p=ROOT/name
    if not p.exists():
        if not net:raise FileNotFoundError(p)
        r=requests.get(url,timeout=(10,180))
        r.raise_for_status()
        tmp=p.with_suffix('.part')
        tmp.write_bytes(r.content)
        tmp.replace(p)
        time.sleep(.4)
    return p

def num(s):
    return float(''.join(s.split()).replace(',','.'))

def parse(net=False):
    ROOT.mkdir(exist_ok=True)
    meta=json.loads(download('france.json',FR.replace('/datasets/','/api/1/datasets/')+'/',net).read_bytes())
    assert meta['license']=='lov2'
    centers=json.loads(download('communes.json',CENTERS,net).read_bytes())
    points={a['code']:a['centre']['coordinates'] for a in centers if a.get('centre')}
    @lru_cache(10000)
    def project(code,u,v):
        if code not in points or not u or not v:return
        x,y=num(u),num(v)
        # The 2023-25 column label says Lambert II. Only the mainland
        # Lambert-93 numeric domain is eligible, with a separate commune check.
        if not 0<x<1300000 or not 6000000<y<7200000:return
        a,b=transform('EPSG:2154','EPSG:4326',[x],[y])
        lat,lon=b[0],a[0]
        l0,p0=points[code]
        if math.hypot((lon-l0)*math.cos(math.radians(lat)),lat-p0)*111.32>8:return
        return (round(lon,8),round(lat,8))
    for res in meta['resources']:
        m=re.fullmatch('Extraction_cyanobacteries_(202[345]).csv',res['title'])
        if not m:continue
        year=m[1]
        assert res['url'].startswith('https://static.data.gouv.fr/resources/')
        p=download('extraction-cyanobacteries-'+year+'.csv',res['url'],net)
        assert res['checksum']['type']=='sha1' and hashlib.sha1(p.read_bytes()).hexdigest()==res['checksum']['value']
        with p.open(encoding='cp1252') as f:
            while not next(f).startswith('Région;'):pass
            for r in csv.reader(f,delimiter=';'):
                if len(r)!=27 or r[16]!='O':continue
                k=r[20].strip()
                if k not in FR_FIELDS and k not in TESTS:continue
                if not r[7] or r[11]!=year or not r[14]:continue
                d=dt.datetime.strptime(r[12],'%d/%m/%Y').date().isoformat()
                assert d.startswith(year)
                metric,unit=FR_FIELDS.get(k,('testing','µg/L'))
                if r[22]!=unit:continue
                raw=r[23].strip()
                if not re.fullmatch('[<>]?[0-9]+(?:,[0-9]+)?',raw):continue
                flag=raw[0] if raw[0] in '<>' else ''
                if flag and metric!='testing':continue
                v=num(raw.lstrip('<>'))
                if v<0 or (metric=='temperature' and v>40) or (metric=='secchi' and not 0<v<=50):continue
                xy=project(r[3],r[8],r[9])
                yield 'France',xy,r[7].strip(),r[6].strip(),d,r[14],r[13],metric,v,unit,k,flag
    p=download('stclair.csv',CA_RAW,net)
    assert hashlib.sha256(p.read_bytes()).hexdigest()=='ca2c167fbaf77e8ec371bf864e136509df716fbde55ec958ba72807170cc8edd'
    with p.open(encoding='latin1')as f:
        for r in csv.DictReader(f):
            if r['Body of Water']!='LAKE ST. CLAIR' or r['Sample Type Code']!='11' or r['Matrix']!='WS':continue
            if r['LIMS Parameter Name'] not in ('Microcystins (total)','Anatoxin-A') or r['Unit Abbreviation']!='UG/L':continue
            if (r['Value Qualifier'],r['Remark Code']) not in (('',''),('< MDL','< MD')):continue
            if not r['Latitude in Dec'] or not r['Longitude in Dec']:continue
            xy=(float(r['Longitude in Dec']),float(r['Latitude in Dec']))
            d=dt.datetime.strptime(r['Collect Date'].split()[0],'%m/%d/%Y').date().isoformat()
            yield 'Canada',xy,r['Station No'],r['Body of Water'],d,r['Sample No'],'','testing',None,'µg/L',r['LIMS Parameter Name'],r['Value Qualifier']

def polygons(rows,net):
    pts=sorted({r[1]for r in rows if r[0]=='France' and r[1]})
    print(len(pts),'unique French stations by position')
    out={};info={}
    for j in range(-40,len(pts),40):
        if j<0:
            a=sorted({r[1]for r in rows if r[0]=='Canada'})
            name='ca66.json'
            url=HYDRO+'?f=json&outSR=4326&where=Hylak_id%3D66&outFields=Hylak_id,Lake_name,Country,Lake_area&returnGeometry=true'
        else:
            a=pts[j:j+40]
            name,url=GEO['geometry_key'](a,'ars')
        p=download(name,url,net)
        obj=json.loads(p.read_bytes())
        assert 'features' in obj and not obj.get('exceededTransferLimit') and (not obj['features'] or obj['spatialReference']['wkid']==4326)
        shore=GEO['Shore'](obj['features'])
        for feature in obj['features']:
            at=feature['attributes']
            i=str(at['Hylak_id'])
            assert info.setdefault(i,(name,at['Lake_name']))[1]==at['Lake_name']
        for xy in a:
            i,state=shore.locate(xy,min_m=30)
            if j<0 and i:assert i=='66'
            out[xy]=(i,state)
        if net:print(j,len(info),len(out))
    return out,info
def northern_ireland(tests):
    folder=DATA.parents[2]/'tasks/AlgaDoc-field/AlgaDoc-toxins'
    meta=json.loads((folder/'AlgaDoc-audit.json').read_bytes())
    rows=runpy.run_path(str(folder/'AlgaDoc-read.py'))['rows'](history=True)
    assert len(rows)==259 and sum(r['qualifier']=='lt_lor'for r in rows)==241
    # Interior markers from HydroLAKES. These are never used as sampling points.
    markers={'1180':[54.620286,-6.406252],'162603':[54.793118,-6.481979]}
    country='United Kingdom'
    links={r['report_year']:r['source_url']for r in rows}
    SOURCES[country]=['DAERA Northern Ireland and NIEA',links['2025'],'Open Government Licence v3.0']
    sites={}
    for r in rows:
        i=r['hylak_id']
        assert i in markers and r['country']==country and r['unit']=='µg/L' and not r['lat'] and not r['lon']
        assert r['verified_sample_point']==r['pixel_eligible']=='0' and r['qualifier'] in ('numeric','lt_lor')
        if r['qualifier']=='lt_lor':assert not r['reported_number'] and r['reporting_limit']=='1'
        else:assert float(r['reported_number'])>=0
        sites[i]=[*markers[i],country,r['lake']]
        flag='lt_lor' if r['qualifier']=='lt_lor' else ''
        tests[i].append([country,r['station'],r['day'],r['uid'],r['analyte']+' '+r['fraction']+' '+r['statistic'],flag])
    return dict(markers=sites,links=links,attribution=meta['attribution'],licences=meta['license_urls'],
        sha256=meta['sha256']['AlgaDoc-results.csv'],fields=len(rows),eligible_for_training=0,
        scope='Named sites linked by report and waterbody polygons. No verified sample coordinates or depth.')

def run(net=False):
    rows=list(parse(net))
    geo,meta=polygons(rows,net)
    records=defaultdict(list)
    keys=Counter((r[0],r[2],r[4],r[5],r[-2]) for r in rows)
    tests=defaultdict(list)
    counts=Counter()
    for country,xy,site,name,date,sid,clock,metric,v,unit,k,flag in rows:
        identity=(country,site,date,sid,k)
        # Discard every row of ambiguous sample-parameter combinations.
        if keys[identity]!=1:counts['duplicate_or_conflict']+=1;continue
        i,state=geo.get(xy,('','crs_or_commune'))
        if not i:counts[state]+=1;continue
        x,y=xy
        key=hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:24]
        if metric=='testing':
            # Only the number of reported tests and qualifiers. Never an inferred
            # concentration, detection, species, exceedance or safety judgement.
            tests[i].append([country,site,date,key,k,flag])
            continue
        assert country=='France' and math.isfinite(v) and not flag
        source,url,license=SOURCES[country]
        method={'CHLA':'Chlorophylle A','TEAU':'Température de l’eau','TRANS':'Secchi'}[k]
        records[i].append(dict(id=key,source=source,source_url=url,license=license,station=site,
                 country=country,lat=y,lon=x,hylak_id=i,site=name,date=date,time_local=clock,
                 method=method,metric=metric,value=v,unit=unit,sampling='bathing water',
                 depth_top_m='',depth_bottom_m='',geometry_file=meta[i][0],sample=sid))
    ni=northern_ireland(tests)
    recent=DATA.parents[2]/'tasks'/'AlgaDoc-field'/'AlgaDoc-recent'
    delta=runpy.run_path(str(recent/'AlgaDoc-import.py'))
    identifiers={r['id'] for a in records.values() for r in a}
    additions=0
    for i,package in delta['bundles']():
        if i not in meta:meta[i]=[None,package['name']]
        for r in package['records']:
            assert r['country']=='Taiwan' and r['id']not in identifiers
            assert r['metric']in ('chlorophyll','secchi','turbidity') and math.isfinite(float(r['value'])) and float(r['value'])>=0
            assert r['license']=='CC BY 4.0' and r['spatial_status']=='within'
            assert dt.datetime.fromisoformat(r['observed_by_utc'])<=dt.datetime.now(dt.timezone.utc)
            identifiers.add(r['id'])
            records[i].append(r)
            additions+=1
    assert additions==sum(1 for _ in delta['samples'](history=True))
    SOURCES['Taiwan']=['Taiwan Ministry of Environment · EWQP / Taipei Feitsui Reservoir Administration',
        'https://wq.moenv.gov.tw/EWQP/zh/ConService/DownLoad/HistoryData.aspx','CC BY 4.0 · station metadata under Taiwan OGDL 1.0']
    for a in records.values():a.sort(key=lambda r:(r['date'],r['id']))
    for a in tests.values():a.sort(key=lambda r:(r[2],r[3]))
    with zipfile.ZipFile(DATA/'AlgaDoc-monitoring.zip','w',compression=zipfile.ZIP_DEFLATED)as z:
        for i,a in records.items():
            z.writestr(i,json.dumps(dict(name=meta[i][1],records=a),ensure_ascii=False,separators=(',',':')))
    summary={}
    for i,a in tests.items():
        assert len(set(r[3] for r in a))==len(a)
        summary[i]=dict(country=a[0][0],n=len(a),stations=len({r[1]for r in a}),start=a[0][2],end=a[-1][2],
                        censored=sum(bool(r[5])for r in a),source=SOURCES[a[0][0]])
    for i,marker in ni['markers'].items():
        summary[i].update(marker=marker,sample_gps=False,unit_of_count='analyte and fraction fields',
            site_dates=len({(r[1],r[2])for r in tests[i]}),reports=ni['links'],reporting_limit_ug_L=1,
            credit=ni['attribution'],licences=ni['licences'],model_input=False)
    save('test-index',summary)
    save('test-coverage',tests)
    def report(items,pos):
        dates=[r[pos]for a in items.values() for r in a]
        return dict(rows=len(dates),lakes=len(items),start=min(dates),end=max(dates),
                lake_days=sum(len({r[pos]for r in a})for a in items.values()))
    audit=dict(sources=SOURCES,downloaded={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(ROOT.iterdir())
                                         if p.name in ('france.json','communes.json','stclair.csv','ca66.json') or p.name.startswith(('extraction-','geo-ars-'))},
               france_projection='Lambert-93 inferred in mainland domain despite Lambert II header. Commune centre within 8 km. Strict lake containment with 30 m minimum shoreline distance.',
               field=report(records,'date'),tests=report(tests,2),excluded_after_source_screen=counts,
               countries={c:dict(by_metric=Counter(r['metric'] for a in records.values() for r in a if r['country']==c),
                        tests=sum(len(a)for a in tests.values()if a[0][0]==c),qualified=sum(bool(r[5])for a in tests.values() for r in a if r[0]==c)) for c in SOURCES})
    audit['northern_ireland']=ni
    audit['station_location_only']=dict(Taiwan=additions)
    audit['downloaded']['AlgaDoc-monitoring-delta.zip']=hashlib.sha256((recent/'AlgaDoc-monitoring-delta.zip').read_bytes()).hexdigest()
    assert len(rows)+ni['fields']+additions==sum(counts.values())+audit['field']['rows']+audit['tests']['rows']
    (DATA/'AlgaDoc-monitoring.json').write_text(json.dumps(audit,indent=1,ensure_ascii=False))
    print(audit['field'],audit['tests'],audit['countries'],counts)
if __name__=='__main__':run('--download' in sys.argv)
