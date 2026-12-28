"""Offline AlgaDoc field ledger. Only a frozen list of fetched inputs is consumed."""
from pathlib import Path
import os,json,io,csv,hashlib,gzip,runpy,math,zipfile,datetime as dt,sys
from collections import Counter,defaultdict
ROOT=Path(__file__).resolve().parent
G=runpy.run_path(str(ROOT/'AlgaDoc-geo.py'))
C=G['F']['C']
D=ROOT.parents[1]/'modules/outlook/data'
PREFIX='AlgaDoc-'
def file(name,folder=C):return folder/(PREFIX+name)
def sha(data):return hashlib.sha256(data).hexdigest()
def atomic(name,b):
    p=file(name,ROOT)
    t=p.with_name(p.name+'.tmp')
    t.write_bytes(b)
    t.replace(p)
def save(name,data):atomic(name,json.dumps(data,indent=2,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()+b'\n')
def write(name,keys,rows):
    out=io.StringIO(newline='')
    w=csv.DictWriter(out,fieldnames=keys,lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    data=out.getvalue().encode()
    atomic(name,gzip.compress(data,mtime=0) if name.endswith('.gz') else data)
FIELDS='id country source source_url license source_file source_record station station_kind site lon lat radius_m hylak_id spatial_status geometry_file date time_local depth_top_m depth_bottom_m sampling metric value unit method flag uncertainty available_utc observed_by_utc'.split()
MATCH='id hylak_id date station metric sensor satellite_metric satellite_value satellite_unit n_cells reference_cells scene status reason'.split()
UNITS={'chlorophyll':'µg/L','secchi':'m','temperature':'°C','turbidity':'NTU'}
def load_input(name):
    b=file(name).read_bytes()
    if sha(b)!=INPUTS[name]['sha256']:raise ValueError('input checksum '+name)
    used.add(name)
    return b
def shared(name):
    b=file(name,D).read_bytes()
    snapshots[name]=sha(b)
    return b
def geo(points,tag):
    # Derived key includes complete coordinates. Read only the exact previously queried geometry.
    key=G['geometry_key'](points,tag)[0]
    obj=json.loads(load_input(key))
    if obj.get('exceededTransferLimit') or (obj['features'] and obj['spatialReference']['wkid']!=4326):raise ValueError(key)
    return key,G['Shore'](obj['features'])
def row(source,name,record,station,site,xy,loc,key,date,metric,value,method,flag,sampling,top='',bottom='',time='',radius='',uncertainty='',kind='station',unit=None,available=''):
    d=dt.date.fromisoformat(date)
    assert '2023-01-01'<=str(d)<='2026-12-27'
    country,author,url=CAT[source]
    i,status=loc
    assert bool(i)==(status=='within')
    val=float(value)
    if not math.isfinite(val) or not (-2<=val<=50 if metric=='temperature' else val>0):
        skips[source+':range:'+metric]+=1;return
    if top!='' and (not 0<=float(top)<=2000 or (bottom!='' and not float(top)<=float(bottom)<=2000)):
        skips[source+':depth:'+metric]+=1;return
    time=time.strip()
    if time:dt.time.fromisoformat(time)
    token=(source,station,date,time,str(top),str(bottom),sampling if source=="au" else "",metric)
    rid=sha(json.dumps(token,ensure_ascii=False).encode())[:24]
    r=dict(zip(FIELDS,[rid,country,author,url,('CC BY 3.0 AU (portal); CC BY 4.0 (description)' if source=='au' else 'MIT' if source.startswith('ch') else 'CC BY 4.0'),name,record,station,kind,site,*xy,radius,i,status,key,date,time,top,bottom,sampling,metric,val,unit or UNITS[metric],method,flag,uncertainty,available,INPUTS[name]['fetched_utc']],strict=True))
    if rid in candidates and candidates[rid]['value']!=val:conflicts.add(rid)
    if rid in candidates:skips[source+':repeat:'+metric]+=1
    else:candidates[rid]=r
CAT={'it1':('Italy','ARPAV EQB','https://opendata.arpa.veneto.it/dataset/laghi-eqb-clorofilla'),
     'it2':('Italy','ARPAV Base','https://opendata.arpa.veneto.it/dataset/laghi-concentrazione-dei-parametri-di-base'),
     'cn':('China','Zhai et al. (2024)','https://doi.org/10.5281/zenodo.12730086'),
     'ch809':('Switzerland','EPFL LéXPLORE · Thetis TRIP2','https://api.datalakes-eawag.ch/datasets/809'),
     'ch851':('Switzerland','EPFL LéXPLORE · Secchi','https://api.datalakes-eawag.ch/datasets/851'),
     'au':('Australia','Australian Capital Territory · Office of Water','https://www.data.act.gov.au/d/kcii-s5em'),
     'fi':('Finland','Syke ja ELY-keskukset · VESLA','https://rajapinnat.ymparisto.fi/api/vesla/2.0/odata/Result_Wide')}
def table(name,enc='utf-8-sig',sep=','):
    return list(csv.reader(io.StringIO(load_input(name).decode(enc)),delimiter=sep))
def italy():
    chl=table('it1.csv','cp1252','\t')
    base=table('it2.csv')
    assert chl[0][9]=='Clorofilla a (µg/l)' and base[0][-1]=='Trasparenza (secchi) m' and base[0][-2].startswith('Temp_ acqua')
    sites=G['italian']()
    key,shore=geo(sites.values(),'it')
    loc={k:shore.locate(xy) for k,xy in sites.items()}
    # Remove any day/parameter already present at the same monitoring point, even with rounded values or inconsistent depths.
    st=json.loads(gzip.decompress(shared('GEMS-stations.json.gz')))
    lookup={}
    for (code,site),xy in sites.items():
        matches=[k for k,v in st.items() if v[1]=='Italy' and v[4].startswith(code+' -') and math.dist(xy,v[-2:])<.001]
        assert len(matches)==1,(code,matches)
        lookup[matches[0]]=code
    existing=set()
    with zipfile.ZipFile(io.BytesIO(shared('GFQA.zip'))) as z:
        for tag,metric in [('Chl-a','chlorophyll'),('TRANS','secchi'),('TEMP','temperature')]:
            for r in csv.reader(io.TextIOWrapper(z.open(tag+'.csv'))):
                if r[0] in lookup and r[1]>='2023-01-01':existing.add((lookup[r[0]],r[1],metric))
    for ix,data in enumerate([chl,base],1):
        for num,r in enumerate(data[1:],2):
            if int(r[0])<2023:continue
            code,site=r[7 if ix==1 else 5],r[2]
            date=str(dt.datetime.strptime(r[8] if ix==1 else r[9],'%d/%m/%Y' if ix==1 else '%d/%m/%y').date())
            assert date[:4]==r[0]
            vals=[('chlorophyll',r[9],'not reported','unknown','')] if ix==1 else [
                ('secchi',r[34],'Secchi disk','disk',''),('temperature',r[33],'in situ',r[8],r[26])]
            for metric,v,method,sampling,depth in vals:
                if not v:continue
                if (code,date,metric) in existing:
                    skips['it:GEMS_overlap:'+metric]+=1;continue
                row('it'+str(ix),'it'+str(ix)+'.csv',num,'ARPAV:'+code,site,sites[code,site],loc[code,site],key,date,metric,v,method,'not reported',sampling,depth)
def china():
    import openpyxl
    older={}
    old=json.loads(load_input('cn-old.json'))
    released=json.loads(load_input('cn1.json'))
    assert old['metadata']['license']['id']==released['metadata']['license']['id']=='cc-by-4.0'
    assert released['metadata']['access_right']=='open'
    for ix,desc in enumerate(old['files']):
        if '2023' not in desc['key']:continue
        raw=load_input('cn-previous-%d.xlsx'%ix)
        assert 'md5:'+hashlib.md5(raw).hexdigest()==desc['checksum']
        wb=openpyxl.load_workbook(io.BytesIO(raw),read_only=True,data_only=True)
        for v in list(wb['Water quality dataset'].values)[1:]:
            if not v[1]:continue
            stamp=dt.datetime.strptime(v[1].strip(),'%Y_%m_%d %H:%M').strftime('%Y_%m_%d %H:%M:%S')
            older[v[2],v[3],stamp]=v[:8]
        wb.close()
    qc_book=openpyxl.load_workbook(io.BytesIO(load_input('cn5.xlsx')),read_only=True)
    assert sum('0 Normal value' in str(r) for r in qc_book.active.values)>=4
    qc_book.close()
    qc={x[0]:x[1:] for x in table('cn6.csv')[1:]}
    meta={x[0]:x for x in table('cn3.csv','gb18030')[1:]}
    obs=table('cn4.csv')
    assert obs[0][5:] == ['Chl-a(μg/L)','TSM(mg/L)','SDD(cm)','WST(°C)']
    lakes=defaultdict(list)
    for x in obs[1:]:
        if x[2].startswith('2023'):lakes[x[1]].append(x)
    for site,rows in lakes.items():
        key,shore=geo([tuple(map(float,x[3:5])) for x in rows],'cn')
        for r in rows:
            oid=r[0];m=meta[oid]
            xy=tuple(map(float,r[3:5]))
            corroborated=False
            if (site!=m[3] or r[2].strip()!=m[4].strip() or math.dist(xy,tuple(map(float,m[5:7])))>.00001):
                prior=older.get((*xy,r[2].strip()))
                if prior is None or any(abs(float(prior[j-1])-float(r[j]))>1e-6 for j in (5,7,8)):
                    skips['cn:conflicting_metadata_points']+=1;continue
                corroborated=True
            date,t=r[2].strip().split()
            for j,metric in [(5,'chlorophyll'),(7,'secchi'),(8,'temperature')]:
                if qc[oid][j-5]!='0':
                    skips['cn:flag:'+metric+':'+qc[oid][j-5]]+=1;continue
                value=float(r[j]) if j!=7 else round(float(r[j])/100,8)
                row('cn','cn4.csv',oid,'Zhai:'+oid,site,xy,shore.locate(xy),key,date.replace('_','-'),metric,value,
                    {5:'YSI EXO1/EXO2 fluorescence',7:'Secchi disk',8:'YSI EXO1/EXO2 temperature'}[j],
                    '0;crosschecked_10434391' if corroborated else '0','disk' if j==7 else 'protocol_depth_range',
                    '' if j==7 else 0.1,'' if j==7 else 0.3,time=t+'+08:00',kind='sampling_point',
                    available=released['created'])
def australia():
    meta=json.loads(load_input('auact.json'))
    assert meta['licenseId']=='CC_30_BY_AUS'
    data=table('auact.csv')
    assert data[0]=='date siteid sitename latitude longitude depth variable value unit'.split()
    coords={(float(r[4]),float(r[3])) for r in data[1:]}
    key,shore=geo(coords,'au')
    loc={pt:shore.locate(pt) for pt in coords}
    for idx,r in enumerate(data[1:],2):
        stamp,code,site,y,x,dep,var,val,unit=r
        assert any(term in site for term in (' Pond','Lake ',' Reservoir'))
        metric={'Chlorophyll a':'chlorophyll','Temperature':'temperature','Turbidity':'turbidity'}[var]
        assert unit==UNITS[metric]
        try:value=float(val)
        except ValueError:
            skips['au:qualified_or_missing:'+metric]+=1;continue
        xy=float(x),float(y)
        samp={'S':'surface','B':'bottom','T':'integrated tube'}.get(dep,'depth')
        z=dep if samp=='depth' else ''
        method='digital probe' if metric=='temperature' else 'manual sample; laboratory, method unspecified'
        row('au','auact.csv',idx,'ACT:'+code,site,xy,loc[xy],key,stamp[:10],metric,value,method,'not reported',samp,z,time=stamp[11:19])
def fi_import(secchi,other=False):
    lib=runpy.run_path(str(ROOT/'AlgaDoc-finland.py'))
    data=list(lib['pages'](load_input))
    assert len(set((r['Sample_Id'],r['Determination_Id']) for _,r in data))==len(data)
    points=lib['point']
    methods={x['Determination_id']:x for x in json.loads(load_input('fi-methods.json'))['value']}
    flags={x['Lippu_Id'] for x in json.loads(load_input('fi-flag.json'))['value']}
    locations={}
    for _,r in data:
        if not r['Flag']:locations[points(r)]=r['Site_Wide']['SiteRadius_m']
    batches=list(lib['groups'](data))
    if secchi:
        sdt=list(lib['sdt_pages'](load_input))
        assert len({r['Sampling_id'] for _,r in sdt})==len(sdt)
        assert any(x['SuureKoodi']=='SDT' and x['SuureNimiEng']=='Secchi depth' for x in json.loads(load_input('fi-params.json'))['value'])
        extra=list(lib['extra_sdt'](sdt,locations))
        for _,r in sdt:
            if float(r['Value'])>0:locations[points(r)]=r['Site_Wide']['SiteRadius_m']
        data+=sdt
    geo_index={}
    for tag,parts in [('fi',batches),('sdt',extra if secchi else [])]:
        for batch in parts:
            key,shore=geo(batch,tag)
            for xy in batch:
                radius=locations[xy]
                geo_index[xy]=key,shore.locate(xy,max(15,radius or 0))
    if other:
        registry={r['Site_Id']:r['Site_Wide'] for name,r in data}
        for chunk in range(0,107,12):
            for ix in range(15):
                name='fi-other-%03d-%02d.json'%(chunk,ix)
                part=json.loads(load_input(name))
                for r in part['value']:
                    r['Site_Wide']=registry[r['Site_Id']]
                    assert points(r) in geo_index and geo_index[points(r)][1][0]
                    data.append((name,r))
                if not part.get('odata.nextLink'):break
            else:raise ValueError('incomplete secondary parameters')
    for name,r in data:
        if r.get('Flag'):
            assert r['Flag'] in flags
            skips['fi:'+r.get('AnalyteCode','CP')+':flag:'+r['Flag']]+=1;continue
        xy=points(r)
        if r.get('AnalyteCode')=='TEMP' and float(r['Value'])<0:
            skips['fi:subzero']+=1;continue
        if r.get('AnalyteCode')!='TEMP' and float(r['Value'])<=0:
            skips['fi:non_positive']+=1;continue
        key,loc=geo_index[xy]
        stamp=dt.datetime.fromisoformat(r['Time'])
        assert stamp.tzinfo is not None
        t=stamp.timetz().isoformat() if stamp.time()!=dt.time() else ''
        if 'Sample_Id' in r:
            det=r['Determination_Id']
            analyte=r.get('AnalyteCode','CP')
            metric={'CP':'chlorophyll','TEMP':'temperature','TURB':'turbidity'}[analyte]
            assert r['DeterminationCode'].startswith(analyte+';')
            if analyte=='CP':assert methods[det]['Analyte']=='Chlorophyll a'
            else:assert float(r['SampleDepthLower_m'] or r['SampleDepthUpper_m'])<=2
            assert r['Unit']=={'CP':'µg/l','TEMP':'°C','TURB':'FNU'}[analyte]
            method=r['DeterminationCode']+' ('+str(det)+')'
            top=r['SampleDepthUpper_m'];bottom=r['SampleDepthLower_m'] or ''
            sample='depth_interval' if bottom and float(bottom)>float(top) else 'depth'
            flag='unflagged'
            rid='/'.join(str(r[x]) for x in ('Sampling_id','Sample_Id','Determination_Id'))
        else:
            assert r['ParameterCode']=='SDT' and r['Unit']=='m'
            metric='secchi';method='Secchi disk (SDT)';top=bottom='';sample='disk'
            flag='not reported';rid=str(r['Sampling_id'])
        row('fi',name,rid,'VESLA:'+str(r['Site_Id']),r['Site'],xy,loc,key,str(stamp.date()),metric,r['Value'],method,
            flag,sample,top,bottom,time=t,unit='FNU' if metric=='turbidity' else None,radius=r['Site_Wide']['SiteRadius_m'] or '',
            uncertainty=r['Uncertainty'] if r.get('Uncertainty') is not None else '')
def finland():fi_import(False)
def finland_sdt():fi_import(True)
def finland_all():fi_import(True,True)
def switzerland():
    from zoneinfo import ZoneInfo
    coords=load_input('ch-geo.html').decode()
    assert '46°30’0.819″ N' in coords and '6°39’39.007″ E' in coords
    xy=(round(6+39/60+39.007/3600,8),round(46+30/60+.819/3600,8))
    key,shore=geo([xy],'ch')
    loc=shore.locate(xy)
    assert loc==('1261','within')
    cat=json.loads(load_input('swiss-datasets.json'))
    license_table=json.loads(load_input('swiss-selection.json'))['licenses']
    assert next(x['name'] for x in license_table if x['id']==6)=='MIT License'
    assert {x['id'] for x in cat if x['id'] in (809,851) and x['licenses_id']==6 and x['embargo']==0}=={809,851}
    data=json.loads(load_input('swiss-file.json'))+json.loads(load_input('swiss-f851.json'))
    files={x['id']:x for x in data}
    for n,name in [(2954806,'swiss-851.csv'),(2695347,'swiss-try.csv'),(2695349,'swiss-2695349.csv'),(2695351,'swiss-2695351.csv')]:
        secchi=files[n]['datasets_id']==851
        assert INPUTS[name]['url'].endswith('/download/csv/'+str(n))
        lines=table(name)
        assert lines[0][0]=='Time (UTC)'
        assert (lines[0][1]=='Secchi Depth (m)' if secchi else lines[0][4]=='Chlorophyll A (mg m-3)')
        valid=[]
        for ix,r in enumerate(lines[1:],2):
            if r[0][:4]<'2023':continue
            if set(r[4 if secchi else 6:])!={'0'}:continue
            if not secchi and not (0<=float(r[2])<=2 and float(r[4])>0):continue
            valid.append((ix,r))
        if not secchi:
            # One actual observation per profile, chosen by depth alone after QA.
            valid=[min(valid,key=lambda item:float(item[1][2]))] if valid else []
        for idx,r in valid:
            t=dt.datetime.fromisoformat(r[0]).astimezone(ZoneInfo('Europe/Zurich'))
            row('ch851' if secchi else 'ch809',name,str(n)+'/'+str(idx),'EPFL:LeXPLORE','LéXPLORE, Lake Geneva',xy,loc,key,
                t.date().isoformat(),'secchi' if secchi else 'chlorophyll',r[1] if secchi else r[4],
                'Secchi disk' if secchi else 'Thetis TRIP2 (chla, mg m-3)','all_0',
                'disk' if secchi else 'shallowest_valid_0_2m','' if secchi else r[2],time=t.isoformat().split('T')[1])
def satellite(rows):
    out=[]
    with zipfile.ZipFile(io.BytesIO(shared('measurements.zip'))) as z:
        days={}
        for r in rows:
            for sensor in ('olci','glcd','aqua'):
                path=sensor+'/'+r['hylak_id']
                if path not in z.NameToInfo:continue
                if path not in days:
                    data=json.loads(z.read(path))
                    days[path]={v[0]:v for v in data}
                    assert len(days[path])==len(data)
                s=days[path].get(r['date'])
                if s is None:continue
                assert math.isfinite(s[3]) and s[1]>=3
                metric='LST_composite_end' if sensor=='aqua' else 'chlorophyll'
                unit='°C' if sensor=='aqua' else 'mg/m³'
                status='context'
                reason='different_metric'
                if sensor=='aqua':reason='composite_not_daily'
                elif r['metric']=='chlorophyll':
                    status='potential'
                    reason='point_vs_lake;no_pixel_match'
                    if r['depth_top_m']=='':reason+=';depth_unknown'
                    elif float(r['depth_bottom_m'] or r['depth_top_m'])>2:reason+=';deep'
                out.append(dict(zip(MATCH,[r['id'],r['hylak_id'],r['date'],r['station'],r['metric'],sensor,metric,s[3],unit,s[1],s[2],s[-1] if sensor=='olci' else '',status,reason],strict=True)))
    return out
def stats(rows):
    dates=[r['date'] for r in rows]
    return dict(rows=len(rows),stations=len(set(r['station'] for r in rows)),days=len(set(dates)),first=min(dates,default=None),last=max(dates,default=None),
        lakes=len({r['hylak_id'] for r in rows if r['hylak_id']}),lake_days=len({(r['hylak_id'],r['date']) for r in rows if r['hylak_id']}),
        metrics=Counter(r['metric'] for r in rows),year=Counter(r['date'][:4] for r in rows))
def build(regions):
    global INPUTS,candidates,conflicts,skips,used,snapshots
    used=set();candidates={};skips=Counter();conflicts=set();snapshots={}
    inputs=[json.loads(x) for x in file('transfer.jsonl').read_text().splitlines()]
    INPUTS={r['key']:r for r in inputs if 'sha256' in r}
    allowed={'italy':italy,'china':china,'australia':australia,'finland':finland,'finland_sdt':finland_sdt,
             'finland_all':finland_all,'switzerland':switzerland}
    for k in regions:allowed[k]()
    records=sorted((r for rid,r in candidates.items() if rid not in conflicts),key=lambda r:(r['country'],r['hylak_id'],r['date'],r['station'],r['metric'],r['id']))
    linked=[r for r in records if r['hylak_id']]
    unlinked=[r for r in records if not r['hylak_id']]
    matches=satellite(linked)
    from statistics import median
    groups=defaultdict(list)
    by_id={r['id']:r for r in linked}
    for m in matches:
        if m['status']=='potential':groups[m['sensor'],m['hylak_id'],m['date']].append(m)
    summary=[]
    for (sensor,i,date),rows in sorted(groups.items()):
        vals=[by_id[x['id']]['value'] for x in rows]
        assert len({x['satellite_value'] for x in rows})==1
        summary.append(dict(sensor=sensor,hylak_id=i,date=date,field_n=len(vals),stations=len({x['station'] for x in rows}),
            field_min_ug_L=min(vals),field_median_ug_L=median(vals),field_max_ug_L=max(vals),
            satellite_mg_m3=rows[0]['satellite_value'],status='potential',verified=0))
    outputs=['field.csv.gz' ,'unlinked.csv.gz','matches.csv.gz']
    for name,fields,rows in zip(outputs,[FIELDS,FIELDS,MATCH],[linked,unlinked,matches]):write(name,fields,rows)
    write('potential.csv','sensor hylak_id date field_n stations field_min_ug_L field_median_ug_L field_max_ug_L satellite_mg_m3 status verified'.split(),summary)
    outputs.append('potential.csv')
    by_lake=defaultdict(list)
    for r in linked:by_lake[r['hylak_id']].append(r)
    inventory=[]
    for i,rr in sorted(by_lake.items(),key=lambda x:int(x[0])):
        counts=stats(rr)
        rec=dict(hylak_id=i,country=rr[0]['country'],sources='|'.join(sorted({x['source'] for x in rr})),
            stations=counts['stations'],rows=len(rr),days=counts['days'],first=counts['first'],last=counts['last'])
        for metric in UNITS:
            rec[metric]=counts['metrics'][metric]
            rec[metric+'_days']=len({x['date'] for x in rr if x['metric']==metric})
        rec['missing_metrics']='|'.join(m for m in UNITS if not rec[m])
        rec['months_with_samples']='|'.join(sorted({x['date'][:7] for x in rr}))
        rec['satellite_matches']='|'.join(sorted({x['sensor']+'@'+x['date'] for x in matches if x['hylak_id']==i}))
        inventory.append(rec)
    write('coverage.csv.gz',list(inventory[0]),inventory)
    outputs.append('coverage.csv.gz')
    audit=dict(regions=regions,linked=stats(linked),unlinked=stats(unlinked),excluded=skips,conflicts=len(conflicts),
        countries={country:stats([r for r in linked if r['country']==country]) for country in sorted(set(r['country'] for r in records))},
        by_metric={m:stats([r for r in linked if r['metric']==m]) for m in UNITS},
        overlap={s:{state:stats([r for r in matches if r['sensor']==s and r['status']==state]) for state in ['context','potential','verified']} for s in ('olci','glcd','aqua')},
        shared_sha256=snapshots,inputs=[INPUTS[k] for k in sorted(used)],sha256={k:sha(file(k,ROOT).read_bytes()) for k in outputs})
    save('audit.json',audit)
    print(audit['linked'],audit['unlinked'],audit['excluded'],audit['conflicts'])
    print('coincidences',Counter((r['sensor'],r['metric'],r['status']) for r in matches))
if __name__=='__main__':build(sys.argv[1:] or ['italy','china','australia','finland_all','switzerland'])
