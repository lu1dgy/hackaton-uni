"""Rebuild the per-country and per-source coverage ledger from the released data."""
import csv,json,gzip,zipfile,io,math
from collections import defaultdict,Counter
from .forecast import DATA,CACHE,load,read,archive
from .archive import day,iso
from .spatial import utc
from .layers import Temperature,LABELS as DEPTHS
from .field import save

LABELS=['Water temperature by layer','Daily NDCI change','Seasonal NDCI anomaly','Spatial NDCI standard deviation',
        'Share of paired area with an optical increase','Weather history','Turbidity','Transparency / Secchi depth',
        'Water level','Currents and mixing indicators','Chlorophyll-a and local calibration','Toxin tests','Filter pressure and treatment records']
CT={'US':'United States','CN':'China','CH':'Switzerland','NL':'Netherlands','JP':'Japan','ES':'Spain','PL':'Poland',
   'NZ':'New Zealand','IT':'Italy','EE':'Estonia','DE':'Germany','AU':'Australia','CA':'Canada','ZA':'South Africa',
   'VN':'Vietnam','BR':'Brazil','UY':'Uruguay','SE':'Sweden','GB':'United Kingdom','FI':'Finland'}
def normalize(c):
    return {'United States of America':'United States','Czechia':'Czech Republic','United Republic of Tanzania':'Tanzania','Russian Federation':'Russia','Viet Nam':'Vietnam','Republic of Serbia':'Serbia','Türkiye':'Turkey'}.get(c,c or 'Unassigned')

def level_countries():
    """Points in Natural Earth Admin-0. Boundary and unassigned points are not forced to a country."""
    import shapefile,shapely
    from shapely.geometry import shape
    with zipfile.ZipFile(CACHE/'countries.data')as z:
        files={s:io.BytesIO(z.read(next(i for i in z.namelist() if i.endswith('.'+s))))for s in ['dbf','shp','shx']}
    world=shapefile.Reader(**files)
    keys=[];geoms=[]
    for r in world.iterShapeRecords():
        keys.append(r.record['ADMIN'])
        geom=shape(r.shape.__geo_interface__)
        if not geom.is_valid:geom=geom.buffer(0)
        geoms.append(geom)
    index=shapely.STRtree(geoms)
    pts=read('ICESat2')
    import numpy as np
    x=np.array([r[:2]for r in pts.values()])
    ids=list(pts)
    matches=index.query(shapely.points(x),predicate='within')
    counts=Counter(matches[0])
    return {ids[i]:keys[j]for i,j in matches.T if counts[i]==1}

def run():
    catalog=read('lakes');extras=read('more-lakes')
    def country(i):
        name=read('names').get(i,[])
        if i in read('field-index') and i not in catalog and i not in extras:return read('field-index')[i]['country']
        if i in read('optical-sites'):return read('optical-sites')[i][1]
        return (name[1] if name and name[1]else None) or (catalog.get(i)or extras.get(i)or [0,0,None])[2]
    out=defaultdict(lambda:dict(records=0,hydro=set(),sites=set(),first='9999',last='',linked_first=None,linked_last=None,linked_n=0))
    anchored=defaultdict(lambda:dict(countries=set(),first='9999',last='',sources=set()))
    layers=defaultdict(lambda:dict(lakes=set(),countries=set(),first='9999',last=''))
    def add(k,src,kind,n,start,end,i=None,c=None,site=None,layer=None):
        if not n:return
        label=normalize(c or country(i))
        if i:
            dates=anchored[k]
            dates['first']=min(dates['first'],start[:10])
            dates['last']=max(dates['last'],end[:10])
            dates['sources'].add(src)
            if label!='Unassigned':dates['countries'].add(label)
        if k==1:
            if layer is None:
                assert src in ('Lakes_cci','Landsat ST','MYD11A2')
                layer='satellite'
            part=layers[layer]
            if i:part['lakes'].add(str(i))
            if label!='Unassigned':part['countries'].add(label)
            part['first']=min(part['first'],start[:10])
            part['last']=max(part['last'],end[:10])
            kind=DEPTHS[layer]+' · '+kind
        a=out[k,src,kind,label]
        a['records']+=int(n)
        if i:
            a['hydro'].add(str(i))
            a['linked_first']=min(a['linked_first'] or '9999',start[:10])
            a['linked_last']=max(a['linked_last'] or '',end[:10])
            a['linked_n']+=int(n)
        if site:a['sites'].add(str(site))
        a['first']=min(a['first'],start[:10]);a['last']=max(a['last'],end[:10])
    for i,site in read('alpine-index').items():
        for name,s in site['series'].items():
            add(s['metric'],'Alplakes · Eawag · '+s['name'],'satellite subset days · '+s['unit'],
              s['n'],s['start'],s['end'],i,c=country(i) or site['location']['country'],
              layer='satellite' if s['metric']==1 else None)
    temp=Temperature(add)
    for i in archive().namelist():
        d=load(archive(),i)
        for k in (1,7,11):add(k,'Lakes_cci','satellite lake-days',len(d),iso(d[0,0]),iso(d[-1,0]),i)
    for i,(n,start,end) in read('GLCD-archive').items():
        add(11,'GLCD250-MOD Part 3' if int(i)>2000 else 'GLCD250-MOD','satellite model lake-days',n,start,end,i)
    for i,sensors in read('observation-index').items():
        for k,key,name in [(1,'aqua','MYD11A2'),(11,'olci','Sentinel-3 OLCI')]:
            a=sensors.get(key)
            if a:add(k,name,'satellite composite ends' if k==1 else 'satellite lake-days',a['n'],a['start'],a['end'],i)
    processed=set()
    for i,lake in read('optical-history').items():
        for r in lake['days']:
            for k,key in enumerate(('change_per_day','season_delta_median','sd','recent_fraction'),2):
                if r[key] is not None:
                    processed.add((i,k,r['date']))
                    add(k,'Sentinel-2','paired optical calculation' if k!=4 else 'optical calculation',1,r['date'],r['date'],i,lake.get('country'))
    for path in DATA.glob('AlgaDoc-spatial-*.json'):
        i=path.stem.split('-')[-1];a=json.loads(path.read_text())
        if a.get('thermal'):
            d=[v['date']for v in a['thermal']]
            add(1,'Landsat ST','satellite scenes',len(d),min(d),max(d),i)
        if not a.get('optical'):continue
        d=a['optical'][0]['date']
        for k,key in [(2,'change_per_day'),(3,'season'),(4,'optical'),(5,'recent')]:
            if key in a and (i,k,d)not in processed:add(k,'Sentinel-2','paired optical calculation' if k!=4 else 'optical calculation',1,d,d,i)
    for i,v in read('power-summary').items():
        add(6,'NASA POWER','gridded days since 2023, six variables',v['complete_days'],*v['complete_range'],i)
    with zipfile.ZipFile(DATA/'AlgaDoc-ERA5.zip')as z:
        for key in z.namelist():
            d=json.loads(z.read(key))['daily']['time']
            add(6,'ERA5','reanalysis days',len(d),d[0],d[-1],key.split('.')[0])
    with zipfile.ZipFile(DATA/'AlgaDoc-field-samples.zip')as z:
        for i in z.namelist():
            for r in json.loads(z.read(i)):
                k={'temperature':1,'turbidity':7,'secchi':8,'chlorophyll':11}[r['metric']]
                if k==1:
                    temp.record(r['source'],'station samples',r['date'],i,r['country'],r['station'],float(r['value']),r['depth_top_m'],'m',r['depth_bottom_m'],r['sampling'],r['unit'])
                    continue
                kind='station centre only · ' if r.get('station_kind')=='station_center_only' else 'station samples · '
                add(k,r['source'],kind+r['unit'],1,r['date'],r['date'],i,r['country'],r['station'])
    for d,i,site,lake,v,x,y in read('Ontario'):
        add(8,'Ontario Lake Partner','Secchi measurements',1,d,d,i,'Canada',site)
    for d,depth,v,n in read('Atitlan')['profiles']:
        temp.record('Atitlán Weiss G','temperature depth medians',d,'870','Guatemala','Weiss G',v,depth)
    for d,delta in read('Atitlan')['delta_1m_20m']:
        add(10,'Atitlán Weiss G','temperature contrasts at 1 and 20 m',1,d,d,'870','Guatemala','Weiss G')
    for d,n,median in read('Victoria')['daily']:
        temp.record('LAVIGAS Lake Victoria','continuous readings, daily median shown',d,'16','Uganda','LAVIGAS transect',median,None,n=n)
    for r in read('GLORIA'):
        for k,j in [(11,9),(7,10),(8,11)]:
            if r[j] is not None:add(k,'GLORIA','field samples',1,r[0],r[0],r[1],CT[r[2]],r[3])
    with zipfile.ZipFile(DATA/'AlgaDoc-GFQA.zip')as z:
        sites=read('GEMS-stations')
        for k,key in [(1,'TEMP'),(7,'TURB'),(8,'TRANS'),(11,'Chl-a')]:
            f=csv.reader(io.TextIOWrapper(z.open(key+'.csv')))
            next(f)
            for r in f:
                i,c=sites[r[0]][:2]
                if k==1:
                    temp.record('UNEP GEMS/Water','field samples',r[1],i,c,r[0],float(r[5]),r[3])
                    continue
                add(k,'UNEP GEMS/Water','field samples',1,r[1],r[1],i,c,r[0])
    for i,src,site,item in read('GEMS-audit')['passed']:
        add(11,'GEMS × '+src.upper(),'local correction, evaluation pairs',item['test'],item['test_start'],item['end'],i,site=site)
    with zipfile.ZipFile(DATA/'AlgaDoc-stations.zip')as z:
        for name in z.namelist():
            if '/' not in name:continue
            metric,i=name.split('/')
            k={'temperature':1,'turbidity':7,'secchi':8,'chlorophyll':11}[metric]
            for r in json.loads(z.read(name)):
                if k==1:
                    temp.record('WQP','reported activity depth',r[0],i,'United States',r[1],r[2],r[4],r[5],tu=r[3])
                    continue
                add(k,'WQP','field samples',1,r[0],r[0],i,'United States',r[1])
    for d,row in read('GEISHA').items():
        for k,key in [(8,'secchi'),(11,'chla')]:
            if any(f.startswith(key) for f in row):add(k,'GEISHA','field days',1,d,d,'1414','Israel','A')
    for name,di,site,fields in [('Stone',3,5,[(1,10),(8,9),(11,14),(12,12),(12,13)]),('GLERL',0,1,[(1,12),(8,11),(11,23),(7,19),(12,20),(12,21)])]:
        for r in read(name)[1:]:
            for k,j in fields:
                if k==1 and r[j].strip():
                    depth,tag=(1,'') if name=='Stone' else (r[3],r[4])
                    temp.record('NOAA '+name,'reported fields incl. qualifiers',r[di],'9','United States',r[site],r[j],depth,method=tag)
                    continue
                if r[j].strip():add(k,'NOAA '+name,'reported fields incl. qualifiers',1,r[di],r[di],'9','United States',r[site])
    link={uid:i for i,row in read('insitu').items() for uid in row.get('nla',[])}
    for uid,r in read('NLA').items():
        cnt=sum(bool(x.get('RESULT')) and not x.get('QA_FLAG') and not x.get('NARS_FLAG') for x in r['toxins'].values())
        if cnt:add(12,'US EPA NLA','unflagged numeric toxin results',cnt,r['date'],r['date'],link.get(uid),'United States',r['site'])
    for d,_,stage,_,_,_ in read('SISAGUA'):
        add(12,'SISAGUA · '+stage,'reported analyte rows',1,d,d,c='Brazil')
    for i,tests in read('test-coverage').items():
        for c,site,d,uid,k,flag in tests:
            if c=='United Kingdom':
                kind='named site fields · '+('below reporting limit' if flag else 'numeric, varying statistics')
                add(12,'DAERA Northern Ireland',kind,1,d,d,i,c,site)
                continue
            src='ARS bathing water' if c=='France' else 'Ontario MECP'
            kind='reported water tests with qualifier' if flag else 'reported water tests'
            add(12,src,kind,1,d,d,i,c,site)
    for i,entry in read('modelled-water').items():
        for model,values in entry['models'].items():
            # Date coverage excludes future output and the current partial UTC day.
            past=[row[0][:10] for row in values['series'] if row[0][:10]<read('flow-audit')['issued']]
            if not past:continue
            kind='modelled daily thermocline depth · m' if model=='simstrat' else 'modelled point velocity vectors · m/s'
            add(10,'Eawag Alplakes · '+model,kind,len(past),past[0],past[-1],i,
                c=country(i) or entry['location']['country'])
    for i,profiles in read('contrasts').items():
        for r in profiles:
            add(10,r['source'],'paired-depth temperature contrast, °C',1,r['date'],r['date'],i,r['country'],r['station'])
    for i,level in read('levels')['lakes'].items():
        for s in level['series']:
            for d,t,cycle,height,rel,error,flag in s['rows']:
                kind='track elevations EGM2008 · '+('preliminary' if flag else 'standard')
                add(9,'NASA & USDA/FAS GWM',kind,1,d,d,i,level['country'],s['target']+'/'+str(s['pass_no']))
    gauges=read('gauge')
    add(9,'Israel Water Authority','gauge days',len(gauges),min(gauges),max(gauges),'1414',site='gauge')
    sites=level_countries()
    links={row[0]:i for i,obj in read('insitu').items()for row in obj.get('altimetry',[])}
    for code,(_,_,_,rows) in read('ICESat2').items():
        if rows:add(9,'ICESat-2','altimetry records',len(rows),min(r[0]for r in rows),max(r[0]for r in rows),links.get(code),sites.get(code,'Unassigned'),code)
    r=read('regions')
    for key,src,n in [('velocity_range','Lake Geneva ADCP','adcp_profiles'),('thermal_range','Lake Geneva thermistor chain','matched_temperature_contrasts')]:
        g=r['Geneva']
        add(10,src,'velocity profiles' if key=='velocity_range'else 'temperature contrasts at 1 and 21 m',g[n],*g[key],'1261','Switzerland',src)
    chain=read('Geneva')
    for d,n,delta,*values in chain['thermal']:
        assert len(values)==len(chain['thermistor_depth'])
        for depth,v in zip(chain['thermistor_depth'],values):
            if v is not None:temp.record('Lake Geneva thermistor chain','daily depth medians',d,'1261','Switzerland','Thermistor chain',v,depth)
    save('temperature-layers',temp.index())
    v=read('ADCP')['time_direction_deg_speed_ms']
    add(10,'NDBC','measured velocity vectors',len(v),v[-1][0],v[0][0],'6','United States','45026')
    model=read('LEOFS')
    for st in model['stations']:add(10,'LEOFS','modeled vectors',len(model['time']),model['time'][0],model['time'][-1],'9','United States',st['id'])
    reports=json.loads((DATA.parents[2]/'tasks/AlgaDoc-filters/AlgaDoc-filters-audit.json').read_bytes())
    assert reports['hydrolakes_matches']==0 and sum(v['distinct_days']for v in reports['systems'].values())==reports['records']
    source_links=read('dated-taxa')['plant_sources']
    operations=[]
    for code,name in [('00304','Alderwood'),('93461','Breitenbush')]:
        sample=reports['systems'][code]
        add(13,'Oregon Health Authority · '+name,'reported daily pressure differences · site-days',
            sample['distinct_days'],sample['first'],sample['last'],c='United States',site=code)
        operations.append(dict(system=name,site_days=sample['distinct_days'],start=sample['first'],end=sample['last'],
            zero_after=sample['days_with_zero_after_psi'],source='https://yourwater.oregon.gov/surface.php?pwsno='+code))
    u=read('in-situ-audit')['bristol']
    add(13,'UWE Bristol','ultrafiltration telemetry records',u['records'],u['first'],u['last'],c='United Kingdom',site='Bristol')
    for k,src,typ,c in [('kirkuk','Kirkuk','plant water checks, not filter telemetry','Iraq'),('sand_filter','Mendeley sand filter','filter effluent turbidity days','Unassigned')]:
        v=r['treatment'][k]
        add(13,src,typ,v['records'],v['start'],v['end'],c=c,site=k)
    rows=[];summary=[]
    with (DATA/'AlgaDoc-coverage.csv').open('w',encoding='utf-8-sig',newline='')as f:
        w=csv.writer(f)
        w.writerow(['metric_id','metric','source','type_or_count_unit','country_or_territory','observations','distinct_HydroLAKES','source_site_ids','first_date','last_date','linked_count','linked_first','linked_last','HydroLAKES_ids'])
        for (k,source,kind,c),a in sorted(out.items()):
            record=[k,LABELS[k-1],source,kind,c,a['records'],len(a['hydro']),len(a['sites']),a['first'],a['last']]
            w.writerow(record+[a['linked_n'],a['linked_first'],a['linked_last'],'|'.join(map(str,sorted(map(int,a['hydro']))))])
            rows.append(record)
    for k,name in enumerate(LABELS,1):
        data=[(src,typ,c,a)for (j,src,typ,c),a in out.items() if k==j]
        ids=set().union(*(s['hydro']for _,_,_,s in data))
        countries={c for _,_,c,_ in data if c!='Unassigned'}
        s=dict(metric=k,label=name,lakes=len(ids),countries=len(countries),country_list=sorted(countries),
               start=min(r['first']for _,_,_,r in data),end=max(r['last']for _,_,_,r in data),sources=sorted({n for n,_,_,_ in data}))
        links=anchored[k]
        s['linked']=dict(lakes=len(ids),countries=len(links['countries']),start=links['first'] if ids else None,
                         end=links['last'] or None,sources=sorted(links['sources']))
        if k==13:
            s['pressure_reports']=dict(credit=reports['credit'],rights=reports['rights'],systems=operations,
                records=reports['records'],source_waterbodies=list(source_links.values()),linked_lakes=0,clogging_labels=0,model_input=False)
        if k==1:
            s['layers']=[dict(key=key,label=label,lakes=len(layers[key]['lakes']),countries=len(layers[key]['countries']),
                               start=layers[key]['first'],end=layers[key]['last'])for key,label in DEPTHS.items() if key in layers]
        print(k,s['lakes'],s['countries'],s['start'],s['end'])
        summary.append(s)
    (DATA/'AlgaDoc-coverage.json').write_text(json.dumps(dict(issued=str(utc()),metrics=summary),indent=1,ensure_ascii=False))
if __name__=='__main__':run()
