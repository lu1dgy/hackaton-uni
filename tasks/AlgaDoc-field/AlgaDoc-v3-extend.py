"""ARSO chemistry and disk readings, plus individually verified VESLA alarm confirmations."""
from pathlib import Path
import runpy,json,csv,collections,datetime as dt,math
R=Path(__file__).resolve().parent
L=runpy.run_path(str(R/'AlgaDoc-v3-sl.py'));G=L['G']
F=runpy.run_path(str(R/'AlgaDoc-field.py'))
def slovenia(read,records):
    license_list=json.loads(read('swiss-selection.json'))['licenses']
    assert any(x['id']==10 and x['name']=='CC BY 4.0' for x in license_list)
    sources=L['sources']()
    assert set(sources)=={1457,1461,1463,1465,1467,1469}
    assert all(r['origin']=='measurement'and r['licenses_id']==10 and 'ARSO'in r['description']for r in sources.values())
    pts=[L['xy'](r)for r in sources.values()]
    key,u=G['geometry_key'](pts,'v3sl')
    assert records[key]['url']==u
    obj=json.loads(read(key));assert obj['spatialReference']['wkid']==4326 and not obj.get('exceededTransferLimit')
    shore=G['Shore'](obj['features'])
    skips=collections.Counter();rows=collections.defaultdict(list)
    for i,v in sorted(sources.items()):
        j='v3-si-'+str(i)+'.json';items=json.loads(read(j))
        assert records[j]['url']=='https://api.datalakes-eawag.ch/files?datasets_id='+str(i)
        assert len(items)==2
        data=next(f for f in items if f['filetype']=='json')
        assert data['datasets_id']==i and any(f['id']==data['filelineage'] and f['filetype']=='nc'for f in items)
        x,y=L['xy'](v);assert (float(data['longitude']),float(data['latitude']))==(x,y)
        h,why=shore.locate((x,y),25)
        file='v3-si-'+str(i)+'-'+str(data['id'])+'.csv'
        assert records[file]['url']=='https://api.datalakes-eawag.ch/download/csv/'+str(data['id'])
        lines=list(csv.reader(read(file).decode('utf-8-sig').splitlines()))
        assert lines[0][1]=='Secchi Depth (m)'and lines[0][3]=='Chlorophyll A - lab (ug/L)'
        assert '[Secchi_qual]'in lines[0][2] and '[Chla_lab_qual]'in lines[0][4]
        for line,r in enumerate(lines[1:],2):
            when=dt.datetime.fromisoformat(r[0])
            if when.year<2023:continue
            assert when.tzinfo and dt.datetime.fromisoformat(data['mindatetime'])<=when<=dt.datetime.fromisoformat(data['maxdatetime'])
            assert when.hour==12 and when.minute==0
            # Identical 12:00:00 timestamps are treated as dates only. No point-level pixel eligibility.
            date=str(when.date());station='ARSO:Datalakes:'+str(i)
            for ix,metric,unit,method,sampling in ((1,'secchi','m','Secchi disk','disk'),(3,'chlorophyll','µg/L','Laboratory chlorophyll a, ARSO','depth_unreported')):
                if r[ix+1]!='0' or r[ix]=='':skips['flagged_or_missing']+=1;continue
                if not math.isfinite(float(r[ix])) or float(r[ix])<=0:skips['nonpositive']+=1;continue
                rid=F['sha'](json.dumps([station,date,metric]).encode())[:24]
                fields=[rid,'Slovenia','Slovenian Environment Agency (ARSO) · Datalakes','https://api.datalakes-eawag.ch/datasets/'+str(i),'CC BY 4.0',
                    file,str(data['id'])+'/'+str(line),station,'station_center_only',v['title'].split(' Secchi Depth')[0],str(x),str(y),'',h,why,key,date,'','','',sampling,
                    metric,r[ix],unit,method,'0;date_only;station_location','','',max(records[k]['fetched_utc']for k in (j,key,file))]
                rows[rid].append(dict(zip(F['FIELDS'],fields,strict=True)))
    out=[]
    for g in rows.values():
        if len(g)>1:skips['repeated_keys']+=len(g);continue
        out.append(g[0])
    return out,skips
def confirmed(old,read,records):
    # Only existing station locations with prior full-radius clearance. These are still station locations.
    site={r['station']:r for r in old if r['country']=='Finland' and r['station_kind']=='station'}
    flags=json.loads(read('fi-flag.json'))['value']
    assert any(x['Lippu_Id']=='C' and 'Confirmed value' in x['SeliteEng']for x in flags)
    methods={x['Determination_id']:x for x in json.loads(read('fi-methods.json'))['value']}
    rows=[];ex=collections.Counter()
    for name,r in runpy.run_path(str(R/'AlgaDoc-finland.py'))['pages'](read):
        if r['Flag']!='C':continue
        st='VESLA:'+str(r['Site_Id'])
        if st not in site:ex['station_not_full_radius_v1']+=1;continue
        reg=site[st];data=r['Site_Wide'];x=float(data['CoordEUREFFIN_WGS84_Long']);y=float(data['CoordEUREFFIN_WGS84_Lat'])
        assert (x,y)==(float(reg['lon']),float(reg['lat']))
        assert r['Unit']=='µg/l'and methods[r['Determination_Id']]['Analyte']=='Chlorophyll a'and 0<r['Value']<1e4
        stamp=dt.datetime.fromisoformat(r['Time'])
        date=str(stamp.date());t=stamp.timetz().isoformat() if stamp.time()!=dt.time()else''
        top=r['SampleDepthUpper_m'];bottom=r['SampleDepthLower_m'] or ''
        assert 0<=float(top)<=float(bottom or top)<=2000
        rid=F['sha'](json.dumps(('fi',st,date,t,str(top),str(bottom),'','chlorophyll'),ensure_ascii=False).encode())[:24]
        method=r['DeterminationCode']+' ('+str(r['Determination_Id'])+')'
        rows.append(dict(reg,id=rid,source_file=name,source_record='/'.join(str(r[k])for k in ('Sampling_id','Sample_Id','Determination_Id')),
              station_kind='station_center_only',site=r['Site'],date=date,time_local=t,depth_top_m=top,depth_bottom_m=bottom,method=method,
              sampling='depth_interval' if bottom and float(bottom)>float(top) else 'depth',metric='chlorophyll',unit='µg/L',value=str(r['Value']),
              flag='C;confirmed_outside_alarm_limit',uncertainty=str(r['Uncertainty']if r['Uncertainty']is not None else''),
              observed_by_utc=records[name]['fetched_utc']))
    return rows,ex
def extend(old,read,records):
    si,ex=slovenia(read,records)
    fi,exc=confirmed(old,read,records)
    linked=[r for r in si if r['hylak_id']]
    return linked+fi,[r for r in si if not r['hylak_id']],dict(slovenia=F['stats'](linked),slovenia_skips=ex,confirmed_above_or_below_alarm=F['stats'](fi),alarm_exclusions=exc)
if __name__=='__main__':
    s=runpy.run_path(str(R/'AlgaDoc-v3.py'));print(extend(list(s['I']['samples'](history=True)),s['read'],s['records'])[2])
