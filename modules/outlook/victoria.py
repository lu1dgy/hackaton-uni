"""Lake Victoria, Uganda · historical field archive, DOI 10.5281/zenodo.4247352."""
from .archive import DATA,CACHE
from .insitu import Shore
from .field import save
import datetime as dt,hashlib,json,math
from collections import defaultdict,Counter
import shapely
import numpy as np
from openpyxl import load_workbook
from itertools import islice
from statistics import median

def number(v,low,high):
    return isinstance(v,(int,float)) and low<=v<=high

def run():
    source=CACHE/'victoria.xlsx'
    meta=json.loads((CACHE/'vic7.web').read_text())
    with source.open('rb') as f:assert 'md5:'+hashlib.file_digest(f,'md5').hexdigest()==meta['files'][0]['checksum']
    assert meta['metadata']['license']['id']=='cc-by-4.0'
    w=load_workbook(source,read_only=True,data_only=True)
    filtered=Counter()
    shore=Shore()
    # The discrete sheet is formatted to the Excel row limit. Only the contiguous surveys
    # at the start have valid stations. Surface sampling counts checked against the paper.
    surface=[]
    for row in w.worksheets[0].iter_rows(min_row=2,max_row=3000,values_only=True):
        if row[5]!='Surface' or not row[0]:continue
        mission,station,depth,x,y,secchi,mixed,chl=[row[k]for k in (0,4,2,8,9,12,15,33)]
        lake=shore.lake(x,y)
        surface.append([mission,station,x,y,depth,secchi if number(secchi,0,100)else None,
                        mixed if number(mixed,0,100)else None,chl if number(chl,0,1000)else None,lake])
    assert Counter(r[0]for r in surface)=={'LAVIGAS_1':26,'LAVIGAS_2':23,'LAVIGAS_3':30}
    # A CTD worksheet has mixed DD/MM and MM/DD Excel dates. Retain it only in the raw archive.
    # These windows are taken from the contiguous GMT log. No day is assigned to discrete samples.
    periods={'Lavigas_1':('2018-03-29','2018-04-11'),'Lavigas_2':('2018-10-25','2018-11-04'),'Lavigas_3':('2019-06-07','2019-06-17')}
    data=[]
    for r in w.worksheets[2].iter_rows(min_row=2,max_col=10,values_only=True):
        k,t,y,x,temp=r[:5]
        if k not in periods or not isinstance(t,dt.datetime) or not number(temp,-2,45) or not number(y,-4,1) or not number(x,30,36):
            filtered['metadata_range']+=1;continue
        d=t.date().isoformat()
        if not periods[k][0]<=d<=periods[k][1]:filtered['date_outside_cruise']+=1;continue
        data.append([t.isoformat(),x,y,temp,k])
    w.close()
    # Test each GPS reading against the polygon (islands excluded). Conservative angular shoreline buffer.
    polygon=None
    for i,ring in zip(shore.ids,shore.rings):
        if i=='16':polygon=ring if polygon is None else polygon.symmetric_difference(ring)
    if polygon is None:raise ValueError('Lake Victoria polygon unavailable')
    inner=polygon.buffer(-.0015)
    shapely.prepare(inner)
    good=shapely.contains_xy(inner,[r[1]for r in data],[r[2]for r in data])
    filtered['geometry']=int((~good).sum())
    dates=defaultdict(list)
    rows=[]
    seen=set()
    for keep,r in zip(good,data):
        if not keep:continue
        if tuple(r[:3]) in seen:filtered['duplicate']+=1;continue
        seen.add(tuple(r[:3]))
        dates[r[0][:10]].append(r[3])
        rows.append(r)
    dates=sorted([d,len(v),round(median(v),3)]for d,v in dates.items())
    summary=dict(source='10.5281/zenodo.4247352',first=dates[0][0],last=dates[-1][0],days=len(dates),
        temperature=len(rows),excluded=filtered,surface=len(surface),surface_inside=sum(r[-1]=='16'for r in surface),
        at_campaign_resolution={q:sum(r[j]!=None for r in surface)for j,q in [(5,'secchi_m'),(6,'mixed_depth_m'),(7,'chlorophyll_ug_l')]})
    save('Victoria',dict(summary=summary,water_temperature_utc_lon_lat_c_mission=rows,daily=dates,
         station_fields=['mission','station','lon','lat','depth_m','secchi_m','mixing_depth_m','chl_a_ug_l','hydro_id'],
         station=surface))
    (DATA/'AlgaDoc-Victoria-audit.json').write_text(json.dumps(summary,indent=2))
    print(summary)
if __name__=='__main__':run()
