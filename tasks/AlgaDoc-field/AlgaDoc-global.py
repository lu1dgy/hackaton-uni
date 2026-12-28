"""Additional field (never model) observations. Raw levels, depths, times and QA preserved."""
import csv,json,runpy,hashlib,datetime as dt,math,os
from zoneinfo import ZoneInfo
from pathlib import Path
from collections import Counter,defaultdict
root=Path(__file__).resolve().parent
F=runpy.run_path(str(root/'AlgaDoc-field.py'))
G=F['G']
def swiss(read,records):
    # Same mooring as the first selection. Check license, original list, and site again.
    g=F['switzerland'].__globals__
    g.update(INPUTS=records,load_input=read,candidates={},conflicts=set(),skips=Counter(),used=set())
    F['switzerland']()
    rows=[r for r in g['candidates'].values()if r['metric']=='chlorophyll']
    assert len(rows)==3 and rows[0]['hylak_id']=='1261'
    sample=rows[0]
    cat={x['id']:x for x in json.loads(read('swiss-file.json'))}
    out=[]
    for n in (2694617,2695541,2695543):
        k=f'v2-swiss-{n}.csv'
        assert records[k]['url']=='https://api.datalakes-eawag.ch/download/csv/'+str(n)
        assert cat[n]['datasets_id']==809
        lines=list(csv.reader(read(k).decode('utf-8-sig').splitlines()))
        assert lines[0][0]=='Time (UTC)' and lines[0][2]=='Depth (m)' and lines[0][4]=='Chlorophyll A (mg m-3)'
        assert all('Binary Error Mask' in name for name in lines[0][6:])
        valid=[(i,r)for i,r in enumerate(lines[1:],2)if set(r[6:])=={'0'} and 0<=float(r[2])<=2 and 0<float(r[4])<1000]
        if not valid:continue
        i,r=min(valid,key=lambda a:float(a[1][2]))
        t=dt.datetime.fromisoformat(r[0])
        assert dt.datetime.fromisoformat(cat[n]['mindatetime'])<=t<=dt.datetime.fromisoformat(cat[n]['maxdatetime'])
        t=t.astimezone(ZoneInfo('Europe/Zurich'))
        rowid=F['sha'](('EPFL:809/'+str(n)+'/'+str(i)).encode())[:24]
        row=dict(sample,id=rowid,source_file=k,source_record=str(n)+'/'+str(i),date=str(t.date()),time_local=t.isoformat().split('T')[1],
                 value=r[4],depth_top_m=r[2],observed_by_utc=records[k]['fetched_utc'],station_kind='moored_profiler')
        out.append({k:str(v)for k,v in row.items()})
    return out
def brazil(read,records):
    file='v2-br.tab'
    header,data=read(file).decode('utf8').split('*/\n')
    assert all(t in header for t in ('PANGAEA.974320','Creative Commons Attribution 4.0 International','Depth water','DEPTH, water [m]','Manta+35'))
    # This is the curated column unit. The description of the sensor mentions cm
    # and NTU, but the table and the parameter definitions explicitly use m and FNU.
    # Turbidity is withheld pending unit confirmation.
    lines=list(csv.reader(data.splitlines(),delimiter='\t'))
    assert [lines[0][i] for i in (2,3,5,7,9,14)]==['Latitude','Longitude','Date/Time','Temp [°C]','Depth water [m]','Chl a [µg/l]']
    sub=[(j,r)for j,r in enumerate(lines[1:],2)if r[5].startswith('2023-')]
    xy=lambda r:(float(r[3]),float(r[2]))
    key,url=G['geometry_key']([xy(r) for j,r in sub],'v2br')
    assert records[key]['url']==url
    shape=json.loads(read(key))
    assert not shape.get('exceededTransferLimit') and shape['spatialReference']['wkid']==4326
    shore=G['Shore'](shape['features'])
    where={xy(r):shore.locate(xy(r),25)for _,r in sub}
    groups=defaultdict(list);skips=Counter()
    for ix,r in sub:
        assert str(dt.date.fromisoformat(r[5]))==r[5] and r[0].endswith(('_Lake','_Reservoir'))
        if float(r[9])<0:skips['negative_depth']+=1;continue
        station='PANGAEA:974320:'+r[0]+':'+r[1]
        for j,metric,unit in ((7,'temperature','°C'),(14,'chlorophyll','µg/L')):
            value=float(r[j])
            assert math.isfinite(value) and 0<value<(50 if j==7 else 1000)
            groups[station,r[5],float(r[9]),metric].append((ix,r,value,unit))
    rows=[]
    for token,items in groups.items():
        if len({a[2]for a in items})>1:skips['conflict_records']+=len(items);continue
        skips['duplicate_records']+=len(items)-1
        station,date,depth,metric=token
        ix,r,value,unit=items[0];lake,status=where[xy(r)]
        rid=F['sha'](json.dumps(token,ensure_ascii=False).encode())[:24]
        rows.append(dict(zip(F['FIELDS'],[rid,'Brazil','Matschullat et al. (2026) · PANGAEA','https://doi.org/10.1594/PANGAEA.974320',
            'CC BY 4.0',file,'table_row_'+str(ix),station,'profile_station',r[0].replace('_',' '),r[3],r[2],'',lake,status,key,
            date,'',r[9],'','profile_layer',metric,str(value),unit,'Eureka Water Probes Manta+35','not reported','','',
            max(records[file]['fetched_utc'],records[key]['fetched_utc'])],strict=True)))
    return rows,dict(br_profile_rows=len(sub),br_skips=skips,br_turbidity_withheld=len(sub))
def extend(read,records):
    ch=swiss(read,records)
    br,info=brazil(read,records)
    everything=br+ch
    linked=[r for r in everything if r['hylak_id']]
    other=[r for r in everything if not r['hylak_id']]
    info.update(added_regions={country:F['stats']([r for r in linked if r['country']==country])for country in sorted({r['country']for r in everything})})
    return linked,other,info
if __name__=='__main__':
    stage=runpy.run_path(str(root/'AlgaDoc-stage.py'))
    print(extend(stage['read'],stage['records'])[2])
