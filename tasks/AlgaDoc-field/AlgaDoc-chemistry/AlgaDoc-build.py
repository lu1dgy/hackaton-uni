"""AlgaDoc. Offline-only assembly from hash-checked source files and original HydroLAKES rings."""
from pathlib import Path
import csv,gzip,io,runpy,sys,hashlib,json,zipfile,math,datetime as dt
from collections import defaultdict,Counter
from decimal import Decimal
from functools import lru_cache
ROOT=Path(__file__).resolve().parent
A=runpy.run_path(str(ROOT/'AlgaDoc-input.py')); H=runpy.run_path(str(ROOT/'AlgaDoc-hydro.py'))
G=runpy.run_path(str(ROOT.parent/'AlgaDoc-geo.py'))
C,OLD,TW,R,D=(A[k]for k in ('C','OLD','TW','R','D'))
FIELDS='id hylak_id country waterbody waterbody_kind station site lon lat coordinate_role site_radius_m geometry_file date sample_time time_basis sample_id sample_kind depth_top_m depth_bottom_m depth_raw source_parameter analyte basis filtration pretreatment method ec_temperature_c source_value source_unit qualifier value unit reported_bound lod loq flag uncertainty_raw available_utc observed_by_utc source source_url license source_file source_row'.split()
URL={'TW_MOENV':'https://wq.moenv.gov.tw/EWQP/zh/ConService/DownLoad/HistoryData.aspx',
     'IT_ARPAV':'https://opendata.arpa.veneto.it/dataset/laghi-concentrazione-dei-parametri-di-base',
     'FI_VESLA':'https://rajapinnat.ymparisto.fi/api/vesla/2.0/odata/Result_Wide',
     'AU_ACT':'https://www.data.act.gov.au/d/kcii-s5em',
     'BR_PANGAEA':'https://doi.org/10.1594/PANGAEA.974320',
     'GEMS_GFQA':'https://doi.org/10.5281/zenodo.18459694'}
LIC={'TW_MOENV':'CC BY 4.0 (measurements) + Taiwan OGDL 1.0 (stations)',
     'AU_ACT':'CC BY 3.0 AU (portal) / CC BY 4.0 (description)'}
# These are distinct even when their numerical units match.
N={'total_nitrogen','nitrate','nitrite','nitrite_plus_nitrate','ammonium','ammonia_unspecified',
   'total_ammoniacal_nitrogen','free_ammonia','dissolved_inorganic_nitrogen','total_dissolved_nitrogen',
   'total_kjeldahl_nitrogen','total_inorganic_nitrogen','total_organic_nitrogen'}
P={'total_phosphorus','orthophosphate','phosphate_unspecified','total_inorganic_phosphorus',
   'dissolved_inorganic_phosphorus','total_dissolved_phosphorus','dissolved_reactive_phosphorus'}
UNITS={**{s:('N','mg N/L')for s in N},**{s:('P','mg P/L')for s in P},
       'dissolved_oxygen':('O2','mg O2/L'),'oxygen_saturation':('O2','%'),'pH':('','pH'),'conductivity':('','µS/cm')}
SHA=lambda b:hashlib.sha256(b).hexdigest()
def dec(v):
    x=Decimal(str(v));assert x.is_finite(),v
    return format(x.normalize(),'f')
def serial(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
def key(*x):return SHA(serial(x))[:24]
def atom(path,data):
    tmp=path.with_name(path.name+'.part')
    tmp.write_bytes(data)
    tmp.replace(path)
def emit(path,rows,fields=None):
    w=io.StringIO(newline='');writer=csv.DictWriter(w,fields or FIELDS,lineterminator='\n')
    writer.writeheader();writer.writerows(rows)
    data=gzip.compress(w.getvalue().encode(),compresslevel=6,mtime=0)
    atom(path,data)
    return SHA(data)
def stats(rows):
    days={r['date']for r in rows}
    return dict(rows=len(rows),eq=sum(r['qualifier']=='eq'for r in rows),lt=sum(r['qualifier']=='lt'for r in rows),
        loq=sum(bool(r['loq'])for r in rows),lakes=len({r['hylak_id']for r in rows if r['hylak_id']}),
        stations=len({r['station']for r in rows}),days=len(days),station_days=len({(r['station'],r['date'])for r in rows}),
        lake_days=len({(r['hylak_id'],r['date'])for r in rows if r['hylak_id']}),countries=len({r['country']for r in rows}),
        start=min(days,default=''),end=max(days,default=''))
def by(rows,col):
    g=defaultdict(list)
    for r in rows:g[r[col] if isinstance(col,str) else col(r)].append(r)
    return {k:stats(v) for k,v in sorted(g.items())}
@lru_cache(None)
def history(folder):
    return {r['key']:r for r in map(json.loads,(folder/'AlgaDoc-transfer.jsonl').read_text().splitlines())if r.get('sha256')}
inputs={}
@lru_cache(None)
def checked(folder,k):
    r=history(folder)[k].copy()
    path=folder/('AlgaDoc-'+k)
    assert SHA(path.read_bytes())==r['sha256'],k
    if k=='tw-sites.csv':r['url']='https://data.gov.tw/dataset/6395'
    assert 'api_key='not in r['url'].lower()
    inputs[k]={j:r[j]for j in ('url','sha256','size','fetched_utc')}
    inputs[k]['cache']=folder.name
    return path
@lru_cache(None)
def shape(folder,k):
    blob=json.loads(checked(folder,k).read_bytes())
    assert not blob.get('exceededTransferLimit') and 'features'in blob
    if blob['features']:assert blob['spatialReference']['wkid']==4326
    return G['Shore'](blob['features'])
@lru_cache(None)
def locate(folder,k,x,y,margin):
    return shape(folder,k).locate((float(x),float(y)),margin)
def site(src,country,station,name,waterbody,kind,x,y,geo,folder=OLD,radius='',margin=15,role='station_center_only',expected=''):
    h,why=locate(folder,geo,x,y,margin)
    if expected:assert h==expected,(station,h,expected,why)
    return dict(source=src,source_url=URL[src],license=LIC.get(src,'CC BY 4.0'),country=country,station=station,site=name,
        waterbody=waterbody,waterbody_kind=kind,lon=str(x),lat=str(y),geometry_file=geo,hylak_id=h,
        coordinate_role=role,site_radius_m=radius,_status=why)
def sample(loc,file,n,d,sampling,depth='',bottom='',depth_raw='',time='',basis='date_only',sid=''):
    assert str(dt.date.fromisoformat(d))==d and '2023-01-01'<=d<'2026-12-28'
    if time:dt.time.fromisoformat(time)
    if depth!='':assert Decimal(depth)>=0
    if bottom!='':assert Decimal(bottom)>=Decimal(depth)
    return dict(loc,source_file=file,source_row=str(n),date=d,sample_time=time,time_basis=basis,sample_kind=sampling,
        depth_top_m=depth,depth_bottom_m=bottom,depth_raw=depth_raw or depth,sample_id=sid)
skips=Counter();candidates=defaultdict(list)
def measurement(s,raw_name,name,val,u,method='',temp='',filtration='unknown',prep='',flag='',unc='',factor=1,lt=False,loq=False):
    src=s['source']
    if val in ('','--',None):
        skips[src+':absent:'+name]+=1;return
    text=str(val)
    lt=lt or text.startswith('<')
    d=Decimal(text.removeprefix('<'))*Decimal(factor)
    assert d.is_finite()
    # Review only, no correction or scaling of suspicious readings.
    if d<0 or (lt and d==0) or (name=='pH' and not 0<=d<=14) or (name=='dissolved_oxygen' and d>30) or (name=='oxygen_saturation' and d>300):
        skips[src+':review_range:'+name]+=1;return
    if src=='GEMS_GFQA' and s['station']=='GEMS:ITA00455' and name=='total_inorganic_phosphorus':
        skips[src+':review_inconsistent_P_units']+=1;return
    assert (not temp or name=='conductivity') and (not loq or lt)
    v=dec(d);basis,unit=UNITS[name]
    row=dict(s,source_parameter=raw_name,analyte=name,basis=basis,unit=unit,source_value=text,source_unit=u,
        filtration=filtration,pretreatment=prep,method=method,ec_temperature_c=temp,qualifier='lt' if lt else 'eq',
        value='' if lt else v,reported_bound=v if lt else '',lod='',loq=v if loq else '',flag=flag,
        uncertainty_raw=unc,available_utc='',observed_by_utc='')
    row={k:str(x)if x is not None else '' for k,x in row.items()}
    # A row number is NOT part of the duplicate test. Different filtration, depth or method cannot be pooled.
    token=tuple(row[k]for k in 'station date sample_time sample_kind depth_top_m depth_bottom_m analyte basis filtration pretreatment method ec_temperature_c'.split())
    row['id']=key(*token)
    assert set(row)==set(FIELDS)|{'_status'}
    candidates[token].append(row)
def taiwan():
    for k in ('tw-history-full.ods','tw-sites.csv','tw-geo.json'):checked(TW,k)
    mod=runpy.run_path(str(ROOT.parent/'AlgaDoc-recent/AlgaDoc-parse.py'))
    rows=mod['load']();locs=mod['sites']()
    spec={12:('酸鹼值','pH',''),13:('導電度','conductivity','μmho/cm25℃'),15:('溶氧(電極法)','dissolved_oxygen','mg/L'),
          16:('溶氧飽和度','oxygen_saturation','%'),19:('總磷','total_phosphorus','mg/L'),
          24:('氨氮','ammonia_unspecified','mg/L'),30:('總氮','total_nitrogen','mg/L')}
    layer={'--':'unspecified','表水':'surface','底水':'bottom','中水':'middle','中上水':'upper middle','中下水':'lower middle'}
    for i,(title,name,u) in spec.items():assert rows[6][i]==title and rows[7][i-8]==u
    for n,r in enumerate(rows[8:],9):
        if r[33]!='無':
            skips['TW_MOENV:unsampled_records']+=1;continue
        assert all(r[j]=='--'for j in (14,20,27,28)),n
        m,hits,dist=locs[r[6]]
        assert (m['sitename'],m['damname'])==(r[2],r[0])
        x,y=m['twd97lon'],m['twd97lat']
        st=site('TW_MOENV','Taiwan','TW:MOENV:'+r[6],r[2],r[0],'reservoir',x,y,'tw-geo.json',TW,margin=9,expected=next(iter(hits),''))
        z='' if r[9]=='--'else r[9]
        s=sample(st,'tw-history-full.ods',n,r[4].replace('/','-'),layer[r[7]],z,depth_raw=r[7]+' | '+r[9],time=r[5],basis='Asia/Taipei')
        for j,(title,name,u)in spec.items():
            measurement(s,title,name,r[j],u,method='electrode' if j==15 else '',temp='25'if j==13 else '')
def finish(target):
    linked=[];unlinked=[];discarded=Counter()
    seen_by=max(v['fetched_utc']for v in inputs.values()if v.get('fetched_utc'))
    for token,g in candidates.items():
        r=g[0]
        if len({(x['qualifier'],x['value'],x['reported_bound'],x['loq'])for x in g})>1:
            discarded[r['source']+':conflicting_replicates']+=len(g);continue
        if len(g)>1:discarded[r['source']+':duplicate']+=len(g)-1
        r['observed_by_utc']=seen_by
        if r['hylak_id']:
            assert r.pop('_status')=='within'
            linked.append(r)
        else:
            unlinked.append(r)
    assert len(linked)+len(unlinked)+sum(discarded.values())==sum(len(g) for g in candidates.values())
    for rows in (linked,unlinked):
        rows.sort(key=lambda r:(int(r['hylak_id']or 0),r['date'],r['station'],r['sample_time'],r['depth_top_m'],r['analyte'],r['id']))
    assert len({r['id']for r in linked+unlinked})==len(linked)+len(unlinked)
    report=dict(schema=FIELDS,version='AlgaDoc-chemistry-1',linked=stats(linked),unlinked=stats(unlinked),by_source=by(linked,'source'),
        by_year=by(linked,lambda r:r['date'][:4]),by_analyte=by(linked,'analyte'),by_country=by(linked,'country'),
        by_kind=by(linked,'waterbody_kind'),reservoir_by_source=by([r for r in linked if r['waterbody_kind']=='reservoir'],'source'),
        by_filtration=by(linked,'filtration'),no_polygon=by(unlinked,'_status'),excluded_duplicates=discarded,
        skipped=skips,observed_by_utc=seen_by,inputs=inputs)
    if 'overlap'in globals():report['overlap']=overlap(linked)
    target.mkdir(exist_ok=True)
    hashes={}
    for f,rows,fields in [('AlgaDoc-chemistry.csv.gz',linked,FIELDS),('AlgaDoc-unlinked.csv.gz',unlinked,FIELDS+['_status'])]:
        hashes[f]=emit(target/f,rows,fields)
    report['sha256']=hashes
    atom(target/'AlgaDoc-audit.json',json.dumps(report,ensure_ascii=False,indent=2,sort_keys=True).encode()+b'\n')
    print(report['linked'],report['unlinked'],discarded)
# A conservative same-station, same-day exclusion for multiple data deliveries.
veneto_days=set();veneto_ids={}
def italy():
    sites=G['italian']();geo='geo-it-f1b054622717.json'
    assert G['geometry_key'](sites.values(),'it')[0]==geo
    st=A['links']();locs={}
    for (code,name),xy in sites.items():
        match,=[k for k,v in st.items()if v[1]=='Italy'and v[4].startswith(code+' -')and math.dist(xy,v[-2:])<.001]
        veneto_ids[code]=match
        locs[code]=site('IT_ARPAV','Italy','ARPAV:'+code,code,name,'reservoir' if st[match][2]=='Reservoir station' else 'lake',*xy,geo)
    fields={11:'ammonium',12:'nitrate',13:'nitrite',14:'total_nitrogen',17:'conductivity',
        19:'orthophosphate',20:'total_phosphorus',22:'dissolved_oxygen',23:'oxygen_saturation',24:'pH'}
    with checked(OLD,'it2.csv').open(encoding='utf-8-sig')as f:
        rows=csv.reader(f);head=next(rows)
        assert 'N-NH4'in head[11] and 'N-NO3'in head[12]and 'N-NO2'in head[13] and '20 °C'in head[17] and 'P-PO4'in head[19]
        for n,r in enumerate(rows,2):
            if r[0]not in A['YEARS']:continue
            day=dt.datetime.strptime(r[9],'%d/%m/%y').date().isoformat()
            assert day[:4]==r[0]
            if any(r[i]for i in fields):veneto_days.add((veneto_ids[r[5]],day))
            integrated=r[8].startswith('INTEGRATO')
            s=sample(locs[r[5]],'it2.csv',n,day,'integrated_euphotic' if integrated else r[8].split()[0].lower(),
                '' if integrated else r[26],depth_raw=r[8]+' | '+r[26])
            for j,name in fields.items():
                u={17:'µS/cm',23:'%',24:'pH'}.get(j,'mg/l')
                assert u in head[j]
                measurement(s,head[j],name,r[j],u,temp='20'if j==17 else '')
def australia():
    meta=json.loads(checked(OLD,'auact.json').read_bytes())
    assert meta['licenseId']=='CC_30_BY_AUS' and 'digital probe'in meta['description']
    spec={'Total Nitrogen as N':('total_nitrogen','mg/L N'),'Total Phosphorus as P':('total_phosphorus','mg/L P'),
          'Ammonia as N':('ammonia_unspecified','mg/L N'),'Nitrite + Nitrate as N':('nitrite_plus_nitrate','mg/L N'),
          'Dissolved Oxygen':('dissolved_oxygen','mg/L'),'pH':('pH','pH Unit'),'Electrical Conductivity @ 25°C':('conductivity','µS/cm')}
    rows=list(csv.reader(checked(C,'act.csv').read_text().splitlines()))[1:]
    xy={(float(r[4]),float(r[3]))for r in rows}
    geo='geo-au-62bcc2da33b3.json'
    assert G['geometry_key'](xy,'au')[0]==geo
    for n,r in enumerate(rows,2):
        stamp,code,label,y,x,d,var,v,u=r
        name,unit=spec[var];assert u==unit
        kind='reservoir' if 'Reservoir'in label else ('pond'if 'Pond'in label else 'lake')
        loc=site('AU_ACT','Australia','ACT:'+code,label,label.split(' at ')[0],kind,x,y,geo)
        sampling={'S':'surface','B':'bottom','T':'integrated_tube'}.get(d,'depth')
        s=sample(loc,'act.csv',n,stamp[:10],sampling,d if sampling=='depth'else '',depth_raw=d,time=stamp[11:19],basis='source_clock_zone_unspecified')
        probe=name in ('dissolved_oxygen','pH','conductivity')
        measurement(s,var,name,v,u,method='in situ digital probe' if probe else 'manual sample, laboratory analysis',temp='25'if name=='conductivity' else '')
def finland():
    mod=runpy.run_path(str(ROOT/'AlgaDoc-fi.py'))
    flags={r['Lippu_Id']:r['SeliteEng']for r in json.load(checked(OLD,'fi-flag.json').open())['value']}
    assert 'quantification limit'in flags['L']
    methods={r['Determination_id']:r for r in json.load(checked(C,'fi-met0.json').open())['value']}
    cor={}
    wanted={'VESLA:'+str(i)for i in mod['STATIONS']}
    with gzip.open(ROOT.parent/'AlgaDoc-v3/AlgaDoc-field.csv.gz','rt')as f:
        for r in csv.DictReader(f):
            if r['station']in wanted and r['geometry_file'].startswith(('geo-fi-','geo-v3fi-')):
                cor.setdefault(r['station'],(r['geometry_file'],r['hylak_id'],r['lon'],r['lat']))
    assert set(cor)==wanted
    spec={'NTOT':'total_nitrogen','PTOT':'total_phosphorus','NO3N':'nitrate','NO2N':'nitrite','NO23N':'nitrite_plus_nitrate',
          'NH4N':'ammonium','PO4P':'phosphate_unspecified','O2D':'dissolved_oxygen','O2S':'oxygen_saturation','PH':'pH','COND':'conductivity'}
    for p in sorted(C.glob('AlgaDoc-fi-obs*.json')):
        file=p.name.removeprefix('AlgaDoc-')
        for n,r in enumerate(json.loads(checked(C,file).read_bytes())['value'],1):
            code=r['AnalyteCode'];name=spec[code]
            met=methods[r['Determination_Id']];flag=r['Flag']or ''
            if flag not in ('','L'):skips['FI_VESLA:flag:'+flag]+=1;continue
            unit=r['Unit']
            assert met['AnalyteCode']==code and unit.strip()==str(met['Unit']or '').strip()
            m=r['Site_Wide'];station='VESLA:'+str(r['Site_Id'])
            geo,h,lon,lat=cor[station]
            x,y=m['CoordEUREFFIN_WGS84_Long'],m['CoordEUREFFIN_WGS84_Lat']
            if (float(x),float(y))!=(float(lon),float(lat)):
                skips['FI_VESLA:coordinate_change']+=1
                continue
            kind='reservoir' if any(t in r['Site'].lower() for t in ('tekoallas','tekojärvi')) else 'basin_unspecified'
            loc=site('FI_VESLA','Finland',station,r['Site'],m['LakeCode'],kind,x,y,geo,radius=m['SiteRadius_m'],expected=h)
            top,bot=r['SampleDepthUpper_m'],r['SampleDepthLower_m']or ''
            stamp=dt.datetime.fromisoformat(r['Time'])
            assert stamp.utcoffset()in (dt.timedelta(hours=2),dt.timedelta(hours=3))
            sid='/'.join(str(r[k])for k in ('Sampling_id','Sample_Id'))
            s=sample(loc,file,n,r['Time'][:10],'depth_interval'if bot and Decimal(bot)>Decimal(top) else 'depth',
                top,bot,top+' | '+bot,r['Time'][11:],'source_offset_midnight_may_be_nominal',sid)
            prep=met['Pretreatments']or ''
            filtr='filtered' if 'Filtration'in prep else 'unknown'
            fac={'µg/l':'0.001','mS/m':'10',' ':'1','mg/l':'1','kyll.%':'1'}[unit]
            temp=''
            if code=='COND':
                assert '25 °C' in met['AnalysisMethod'];temp='25'
            measurement(s,code+' | '+met['Analyte'],name,r['Value'],unit,method=r['DeterminationCode']+' ('+str(r['Determination_Id'])+') '+(met['AnalysisMethod']or ''),
                prep=prep,filtration=filtr,factor=fac,temp=temp,flag=flag,unc=r['Uncertainty'],lt=flag=='L',loq=flag=='L')
def brazil():
    file='v2-br.tab'
    header,data=checked(OLD,file).read_text().split('*/\n')
    assert all(t in header for t in ('PANGAEA.974320','Creative Commons Attribution 4.0 International','DEPTH, water [m]','Manta+35'))
    rows=list(csv.reader(data.splitlines(),delimiter='\t'))
    assert [rows[0][i]for i in (9,10,12,13)]==['Depth water [m]','EC [µS/cm]','O2 sat [%]','O2 [mg/l]']
    geo='geo-v2br-60af2a66b7b1.json'
    for n,r in enumerate(rows[1:],2):
        if r[5][:4]not in A['YEARS']:continue
        if Decimal(r[9])<0:skips['BR_PANGAEA:negative_depth_record']+=1;continue
        station='PANGAEA:974320:'+r[0]+':'+r[1]
        kind='reservoir' if r[0].endswith('_Reservoir')else 'lake'
        st=site('BR_PANGAEA','Brazil',station,r[1],r[0].replace('_',' '),kind,r[3],r[2],geo,margin=25,role='profile_station')
        s=sample(st,file,n,r[5],'profile_layer',dec(r[9]),depth_raw=r[9])
        skips['BR_PANGAEA:withhold_pH_series']+=1
        for j,name,u in ((10,'conductivity','µS/cm'),(12,'oxygen_saturation','%'),(13,'dissolved_oxygen','mg/l')):
            measurement(s,rows[0][j],name,r[j],u,method='Eureka Water Probes Manta+35')

def gems():
    """Use a verified copy of the original data with exact station intersections."""
    spec={'NH4N':'total_ammoniacal_nitrogen','NH3N':'free_ammonia','TN':'total_nitrogen',
          'TIN':'total_inorganic_nitrogen','DIN':'dissolved_inorganic_nitrogen',
          'TDN':'total_dissolved_nitrogen','TON':'total_organic_nitrogen','TKN':'total_kjeldahl_nitrogen',
          'NO3N':'nitrate','NO2N':'nitrite','NOxN':'nitrite_plus_nitrate','TP':'total_phosphorus',
          'TIP':'total_inorganic_phosphorus','DIP':'dissolved_inorganic_phosphorus',
          'DRP':'dissolved_reactive_phosphorus','TDP':'total_dissolved_phosphorus',
          'O2-Dis-Sat':'oxygen_saturation','O2-Dis':'dissolved_oxygen','EC':'conductivity','pH':'pH'}
    archive=R/'GFQA.zip'
    meta=json.loads((R/'gemmeta').read_text())
    assert 'https://doi.org/'+meta['doi']==URL['GEMS_GFQA'] and meta['metadata']['license']['id']=='cc-by-4.0'
    with archive.open('rb')as f:assert 'md5:'+hashlib.file_digest(f,'md5').hexdigest()==meta['files'][0]['checksum']
    with archive.open('rb')as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
    stamp=dt.datetime.fromtimestamp(archive.stat().st_mtime,dt.timezone.utc).isoformat()
    inputs['GFQA.zip']=dict(url=URL['GEMS_GFQA'],sha256=sha,size=archive.stat().st_size,fetched_utc=stamp,cache=R.name)
    st=A['links']()
    locations={}
    for names,file,url in H['batches']():
        checked(C,file)
        assert inputs[file]['url']==url
        for k in names:
            h,country,kind,water,place,x,y=st[k]
            assert kind in ('Lake station','Reservoir station') and k not in locations
            row=site('GEMS_GFQA',country,'GEMS:'+k,place,water,kind.split()[0].lower(),x,y,file,folder=C,margin=30)
            if h and row['hylak_id'] and h!=row['hylak_id']:
                row.update(hylak_id='',_status='polygon_disagreement')
            locations[k]=row
    keys={k.encode() for k in st}
    with zipfile.ZipFile(archive) as z:
        params={r[0]:r for r in csv.reader(io.TextIOWrapper(z.open('GEMStat_parameter_metadata.csv'),encoding='latin1'))}
        assert spec.keys()<=params.keys()
        for group in A['GFQA']:
            file=group+'.csv'
            with z.open(file)as f:
                next(f)
                for n,line in enumerate(f,2):
                    a=line.split(b',',2)
                    if len(a)!=3 or a[0].strip(b'"')not in keys or a[1].strip(b'"')[:4] not in (b'2023',b'2024',b'2025',b'2026'):continue
                    r,=csv.reader([line.decode('latin1')])
                    k,day,clock,depth,code,method,flag,val,u,quality,integrated,note,lic=r
                    if quality not in ('Good','Fair') or flag not in ('','<') or integrated or note or lic:
                        skips['GEMS_GFQA:quality_or_flag']+=1;continue
                    if (k,day)in veneto_days:
                        skips['GEMS_GFQA:ARPAV_station_day']+=1;continue
                    if not depth or Decimal(depth)<0:
                        skips['GEMS_GFQA:missing_depth']+=1;continue
                    expected={'EC':'µS/cm','pH':'---','O2-Dis-Sat':'%'}.get(code,'mg/l')
                    assert u==expected and code in spec,(code,u)
                    s=sample(locations[k],file,n,day,'depth',dec(depth),depth_raw=depth,time=clock,basis='unspecified_noon_may_be_nominal')
                    measurement(s,code,spec[code],val,u,method='GEMStat '+method,flag=quality+' '+flag if flag else quality,lt=flag=='<')


if __name__=='__main__':
    for source in (taiwan,italy,australia,finland,brazil,gems):
        source()
        print(source.__name__,len(candidates),flush=True)
    finish(ROOT/'AlgaDoc-release')
