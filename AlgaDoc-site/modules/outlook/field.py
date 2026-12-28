"""Independent measurements and modelled hydrodynamics. No nearest-lake or time imputation."""
import csv,datetime as dt,io,tarfile,zipfile,json,gzip,hashlib,struct
from collections import defaultdict, Counter
import numpy as np
import requests
from .archive import DATA,CACHE,day,iso,load

LEVEL='https://data.gov.il/api/3/action/datastore_search?resource_id=2de7b543-e13d-4e7e-b4c8-56071bc4d3c8&limit=32000'
NLA='https://www.epa.gov/system/files/other-files/2024-08/nla22_'
ERIE='https://www.ncei.noaa.gov/archive/archive-management-system/OAS/bin/prd/jquery/download/187718.2.2.tar.gz'
LEOFS='https://www.ncei.noaa.gov/thredds/fileServer/model-leofs/2026/12/leofs.t18z.20261210.stations.nowcast.nc'
BUOY='https://www.ndbc.noaa.gov/data/realtime2/45026.adcp'
ELEV='https://zenodo.org/api/records/17567416/files/'
def raw(file,url,expected=None):
    p=CACHE/file
    if not p.is_file():
        resp=requests.get(url,timeout=120)
        resp.raise_for_status()
        p.write_bytes(resp.content)
    b=p.read_bytes()
    if expected and hashlib.md5(b).hexdigest()!=expected: raise ValueError(file)
    return b

def save(name,rows):
    b=json.dumps(rows,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
    (DATA/f'AlgaDoc-{name}.json.gz').write_bytes(gzip.compress(b,mtime=0))

def levels():
    source=json.loads(raw('klevel',LEVEL))['result']
    assert source['total']==len(source['records'])
    obs={r['Survey_Date'][:10]:r['Kinneret_Level'] for r in source['records']}
    save('gauge',obs)
    return len(obs)

def epa():
    def table(name):
        b=raw('nla22_'+name+'.csv',NLA+name+'.csv')
        return csv.DictReader(io.StringIO(b.decode('latin-1')))
    sites={r['UID']:r for r in table('siteinfo') if r['INDEX_LAT_DD'] and r['INDEX_LON_DD']}
    visits={}
    for r in table('waterchem_wide'):
        site=sites.get(r['UID'],{})
        measures={k:{col:r[k+'_'+col] for col in ('RESULT','UNITS','QA_FLAG','NARS_FLAG','MDL','RL') if k+'_'+col in r}
                  for k in ('CHLA','TURB','PTL','NTL','PH','COND','NITRATE_NITRITE_N','AMMONIA_N')}
        visits[r['UID']]=dict(site=r['SITE_ID'],name=site.get('GNIS_NAME'),date=dt.datetime.strptime(r['DATE_COL'],'%m/%d/%Y').date().isoformat(),
            lat=site.get('INDEX_LAT_DD'),lon=site.get('INDEX_LON_DD'),chem=measures,toxins={})
    for r in table('algaltoxins'):
        visits[r['UID']]['toxins'][r['ANALYTE']]={k:r[k] for k in ['RESULT','RESULT_UNITS','MDL','RL','QA_FLAG','NARS_FLAG','DATE_ANALYZED','NOT_COLLECTED']}
    for r in table('secchi'):
        visits[r['UID']]['secchi']={k:r[k] for k in ('DISAPPEARS','REAPPEARS','CLEAR_TO_BOTTOM','NARS_FLAG')}
    save('NLA',visits)
    return dict(visits=len(visits),sites=len({x['site'] for x in visits.values()}),positions=sum(bool(x['lat']) for x in visits.values()),
         toxins=sum(len(x['toxins']) for x in visits.values()),quantified_unflagged=sum(t['RESULT']!='' and not t['NARS_FLAG'] and not t['QA_FLAG'] for x in visits.values() for t in x['toxins'].values()),
         secchi=sum('secchi' in x for x in visits.values()))

def matches(i,values):
    with zipfile.ZipFile(DATA/'AlgaDoc-water.zip') as z: a=load(z,i)
    cases=[[iso(x[0]),float(x[1]),float(np.median(values[iso(x[0])]))] for x in a if iso(x[0]) in values]
    save(f'match-{i}',cases)
    if len(cases)<3:return dict(n=len(cases))
    x,y=np.asarray([r[1:] for r in cases]).T
    from scipy.stats import spearmanr
    return dict(n=len(x),from_date=cases[0][0],to_date=cases[-1][0],spearman=float(spearmanr(x,y).statistic),mae=float(np.abs(x-y).mean()),bias_sat_minus_lab=float((x-y).mean()))

def erie():
    with tarfile.open(fileobj=io.BytesIO(raw('erie.tar.gz',ERIE))) as t:
        b=t.extractfile(next(x for x in t.getnames() if x.endswith('_2012_2018_v2.csv'))).read()
    rows=list(csv.reader(io.StringIO(b.decode('latin-1'))))
    out=[]
    values=defaultdict(list)
    for row in rows[1:]:
        if not any(row):continue
        row[0]=dt.datetime.strptime(row[0],'%m/%d/%Y').date().isoformat()
        if row[4].lower()=='surface':
            try:
                if float(row[23])>=0: values[row[0]].append(float(row[23]))
            except ValueError:pass
        out.append(row)
    save('GLERL',[rows[0]]+out)
    return dict(samples=len(out),dates=len(set(r[0] for r in out)),secchi=sum(bool(r[11]) for r in out),
                particulate_mc_reported=sum(bool(r[20]) for r in out),dissolved_mc_reported=sum(bool(r[21]) for r in out),
                comparison=matches(9,values))

def geisha():
    archive=DATA.parents[2]/'tasks/AlgaDoc-history/AlgaDoc-Kinneret.zip'
    with zipfile.ZipFile(archive) as z:
        rows=list(csv.DictReader(io.StringIO(z.read(next(x for x in z.namelist() if 'GEISHA-chemistry' in x)).decode())))
    obs=defaultdict(dict)
    chla=defaultdict(list)
    for r in rows:
        date=dt.datetime.strptime(r['date_dd_mm_yyyy'],'%d-%m-%Y').date().isoformat()
        if not np.isfinite(float(r['value'])): continue
        obs[date][r['variable']+'@'+r['depth_m']]=float(r['value'])
        if r['variable']=='chla_ug_l':chla[date].append(float(r['value']))
    save('GEISHA',obs)
    return dict(dates=len(obs),chl_dates=len(chla),secchi=sum(any('secchi' in key for key in values) for values in obs.values()),comparison=matches(1414,chla))

def currents():
    import h5py
    with h5py.File(io.BytesIO(raw('nowcast.nc',LEOFS))) as f:
        assert f['time'].attrs['units']==b'seconds since 2015-01-01 00:00:00'
        t=[(dt.datetime(2015,1,1)+dt.timedelta(seconds=round(float(s)))).isoformat()+'Z' for s in f['time'][:]]
        stations=[]
        for j in range(len(f['lat'])):
            uv=np.stack([f[k][:,0,j] for k in ('u','v')],1)
            if not np.isfinite(uv).all() or np.max(abs(uv))>10:continue
            stations.append(dict(id=f['name_station'][j].tobytes().decode().strip('\x00 '),lat=float(f['lat'][j]),lon=float(f['lon'][j])%360-360,
                            sigma=float(f['siglay'][0,j]),uv_ms=np.round(uv.astype(float),5).tolist()))
        save('LEOFS',dict(time=t,stations=stations))
    buoy=raw('ndcurrent',BUOY).decode('ascii')
    rows=[]
    for line in buoy.splitlines()[2:]:
        a=line.split()
        if len(a)<8 or a[5]!='1' or 'MM' in a[6:8]: continue
        if not 0<=float(a[6])<=360 or not 0<=float(a[7])<999:continue
        rows.append([dt.datetime(*map(int,a[:5])).isoformat()+'Z',int(a[6]),float(a[7])/100])
    save('ADCP',dict(station='45026',lat=41.982,lon=-86.619,depth_m=1,time_direction_deg_speed_ms=rows))
    return dict(LEOFS_stations=len(stations),LEOFS_datetimes=len(t),LEOFS_end=t[-1],ADCP_samples=len(rows),ADCP_last=max(r[0] for r in rows))

def reservoirs():
    import shapefile
    path='reservoir_points.zip'
    b=raw(path,ELEV+path+'/content','e4cf67e2c19f435d546cce16ab106667')
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        f=shapefile.Reader(**{k:io.BytesIO(z.read('reservoir_points.'+k)) for k in ('shp','shx','dbf')})
        points={int(r.record.IDD):[*r.shape.points[0],r.record.Name] for r in f.iterShapeRecords()}
    path='reservoir_altimeter_.csv'
    b=raw(path,ELEV+path+'/content','dfcfa52a78580882e9b1063701ff2be9')
    rows=csv.reader(io.StringIO(b.decode()))
    next(rows)
    store={}
    missing=0
    for r in rows:
        i=int(r[0])
        data=[s for s in r[1:] if s]
        n=len(data)//2
        if n==0 or i not in points or len(data)%2 or sum('/' in x for x in data)!=n:
            missing+=1
            continue
        dates=[dt.datetime.strptime(s,'%Y/%m/%d').date().isoformat() for s in data[:n]]
        store[i]=[*points[i],sorted(zip(dates,map(float,data[n:])))]
    save('ICESat2',store)
    return dict(reservoirs=len(store),points=len(points),excluded=missing,observations=sum(len(x[3]) for x in store.values()))
if __name__=='__main__':
    report={}
    for fn in [levels,geisha,erie,epa,currents,reservoirs]:
        report[fn.__name__]=fn()
        print(fn.__name__,report[fn.__name__])
    (DATA/'AlgaDoc-field.json').write_text(json.dumps(report,indent=2))
