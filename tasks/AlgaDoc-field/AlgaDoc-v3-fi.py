"""Finnish event coordinates only. Never use a station centre in place of a sample."""
from pathlib import Path
import csv,gzip,sys,json,runpy,math,datetime as dt,collections,hashlib,shapely
from urllib.parse import urlencode
R=Path(__file__).resolve().parent
A=runpy.run_path(str(R/'AlgaDoc-v3-fetch.py'));C=A['C'];path=A['path']
G=runpy.run_path(str(R/'AlgaDoc-geo.py'))
I=runpy.run_path(str(R/'AlgaDoc-global/AlgaDoc-import.py'))
F=runpy.run_path(str(R/'AlgaDoc-field.py'))
def coords(e):return float(e['KoordErLong']),float(e['KoordErLat'])
def pages(d):
    pts=sorted(set(coords(r) for r in d),key=lambda xy:(round(xy[1]),xy))
    for i in range(0,len(pts),40):yield pts[i:i+40]
def acquire():
    ev=A['earlier']('v2-fi-ev-00.json')['value']
    for group in pages(ev):
        k,u=G['geometry_key'](group,'v3fi')
        p=A['F']['get'](k,u,11_000_000)
        print(k,p.stat().st_size,flush=True)
def process(read,records):
    ev=json.loads(read('v2-fi-ev-00.json'))['value']
    events={r['Naytteenotto_Id']:r for r in ev}
    assert len(events)==len(ev)
    location={}
    for pts in pages(ev):
        k,u=G['geometry_key'](pts,'v3fi')
        assert records[k]['url']==u
        blob=json.loads(read(k))
        assert not blob.get('exceededTransferLimit') and (not blob['features']or blob['spatialReference']['wkid']==4326)
        sh=G['Shore'](blob['features'])
        for xy in pts:location[xy]=k,sh.locate(xy,15)
    columns=json.loads(read('v2-site.json'))['value']
    assert {x['Nimi']for x in columns if x['Taulu']=='Naytteenotto' and 'WGS84'in (x.get('KuvausEnglanniksi') or '')} >= {'KoordErLat','KoordErLong'}
    site={};obs={};old=[]
    for k in ('field.csv.gz','unlinked.csv.gz'):
        for r in I['read'](k):
            if r['country']!='Finland':continue
            sid=int(r['station'].split(':')[1])
            if r['station_kind']=='station' or r['station_kind']=='station_center_only':
                site[sid]=(float(r['lon']),float(r['lat']),float(r['radius_m']or 0))
            if int(r['source_record'].split('/')[0]) in events:
                obs[r['source_record']]=r
                if r['hylak_id']:old.append(r)
    for r in csv.DictReader(gzip.open(R/'AlgaDoc-unlinked.csv.gz','rt')):
        if r['country']=='Finland' and int(r['source_record'].split('/')[0]) in events:
            site[int(r['station'].split(':')[1])]=(float(r['lon']),float(r['lat']),float(r['radius_m']or 0))
    def geocode(event):
        x,y=coords(event);k,(h,why)=location[x,y]
        st=site.get(event['Paikka_Id'])
        if not st:return k,'','site_unknown'
        if math.hypot((x-st[0])*111800*math.cos(math.radians(min(y,st[1]))),(y-st[1])*111800)>st[2]:return k,'','outside_radius'
        return k,h,why
    points=[]
    for r in old:
        event=events[int(r['source_record'].split('/')[0])]
        assert r['station']=='VESLA:'+str(event['Paikka_Id']) and (r['date']+'T'+(r['time_local'][:8]or'00:00:00'))==event['Aika']
        k,h,why=geocode(event)
        if h!=r['hylak_id']or r['metric']=='temperature':continue
        x,y=coords(event)
        points.append(dict(r,lon=str(x),lat=str(y),station_kind='sampling_event',geometry_file=k,radius_m='',
         observed_by_utc=max(r['observed_by_utc'],records[k]['fetched_utc'],records['v2-fi-ev-00.json']['fetched_utc'])))
    skips=collections.Counter();new=[];unlinked=[]
    station_ids=sorted({r['Paikka_Id']for r in ev})
    groups=collections.defaultdict(list)
    for i in range(0,len(station_ids),10):
        for page in range(10):
            file='v3-fi-turb-%03d-%02d.json'%(i,page)
            obj=json.loads(read(file))
            for r in obj['value']:
                if r['Sampling_id']not in events:continue
                e=events[r['Sampling_id']]
                t=dt.datetime.fromisoformat(r['Time'])
                assert t.replace(tzinfo=None)==dt.datetime.fromisoformat(e['Aika'])and e['Paikka_Id']==r['Site_Id']
                assert r['AnalyteCode']=='TURB'and r['Unit']=='FNU' and r['DeterminationCode'].startswith('TURB;')
                source_record='/'.join(str(r[z])for z in ('Sampling_id','Sample_Id','Determination_Id'))
                if source_record in obs:
                    assert obs[source_record]['metric']=='turbidity' and float(obs[source_record]['value'])==float(r['Value'])
                    skips['already_in_v2']+=1;continue
                if r['Flag']or r['Value']<=0:skips['flag_or_nonpositive']+=1;continue
                depth=r['SampleDepthUpper_m'];bottom=r['SampleDepthLower_m']or''
                if not 0<=float(depth)<=float(bottom or depth)<=2000:skips['depth']+=1;continue
                k,h,why=geocode(e)
                x,y=coords(e);station='VESLA:'+str(r['Site_Id']);date=str(t.date())
                tim=t.timetz().isoformat()if t.time()!=dt.time()else''
                token=('fi',station,date,tim,str(depth),str(bottom),'','turbidity')
                rid=F['sha'](json.dumps(token,ensure_ascii=False).encode())[:24]
                method=r['DeterminationCode']+' ('+str(r['Determination_Id'])+')'
                entry=dict(zip(F['FIELDS'],[rid,*F['CAT']['fi'],'CC BY 4.0',file,source_record,station,'sampling_event',r['Site'],str(x),str(y),'',h,why,k,date,tim,depth,bottom,
                    'depth_interval'if bottom and float(bottom)>float(depth)else'depth','turbidity',str(r['Value']),'FNU',method,'unflagged',str(r['Uncertainty']if r['Uncertainty']is not None else''),'',
                    max(records[q]['fetched_utc']for q in (file,k,'v2-fi-ev-00.json'))],strict=True))
                groups[rid].append(entry)
            if not obj.get('odata.nextLink'):break
    for rid,g in groups.items():
        if len(g)!=1:skips['repeated_or_conflict']+=len(g);continue
        (new if g[0]['hylak_id']else unlinked).append(g[0])
    return new,unlinked,points,skips
def main():
    stage=runpy.run_path(str(R/'AlgaDoc-stage.py'))
    a,b,c,excluded=process(stage['read'],stage['records'])
    print(F['stats'](a),len(b),F['stats'](c),excluded,flush=True)
    return c
def candidates(points):
    grouped=collections.defaultdict(list)
    for r in points:
        if r['metric']!='chlorophyll' or not r['time_local'] or not r['depth_top_m'] or float(r['depth_bottom_m']or r['depth_top_m'])>2:continue
        if not '05'<=r['date'][5:7]<='09':continue
        grouped[r['date']].append(r)
    for day,rows in sorted(grouped.items()):
        x=[float(r['lon'])for r in rows];y=[float(r['lat'])for r in rows]
        box=','.join(map(str,(min(x)-.01,min(y)-.01,max(x)+.01,max(y)+.01)))
        params={'collections':'sentinel-3-olci-wfr-l2-netcdf','bbox':box,'datetime':day+'T00:00:00Z/'+day+'T23:59:59Z','limit':50,'fields':'id,geometry,properties.datetime,properties.eo:cloud_cover'}
        yield day,rows,'v3-fis-'+day+'.json','https://planetarycomputer.microsoft.com/api/stac/v1/search?'+urlencode(params)
def choose():
    jobs=[]
    for day,rows,key,url in candidates(main()):
        if not path(key).exists():continue
        for it in A['earlier'](key)['features']:
            geo=shapely.geometry.shape(it['geometry'])
            cloud=it['properties']['eo:cloud_cover']
            matched=[]
            for r in rows:
                if not geo.contains(shapely.Point(float(r['lon']),float(r['lat']))):continue
                # SYKE's fixed offset and local Finnish summer time must both be within 3h.
                t=dt.datetime.fromisoformat(r['date']+'T'+r['time_local'])
                offset=(t-dt.datetime.fromisoformat(it['properties']['datetime'])).total_seconds()/3600
                if max(abs(offset),abs(offset-1))<2.96:matched.append(r)
            if matched and cloud<=50:
                jobs.append((cloud-10*len(matched),day,it['id'],matched))
    seen=set()
    for x in sorted(jobs):
        if x[1]in seen:continue
        seen.add(x[1]);yield x
if __name__=='__main__':
    if '--fetch'in sys.argv:
        acquire()
        for day,rows,key,url in candidates(main()):
            try:A['get'](key,url,300000)
            except Exception as exc:print('skip',key,str(exc)[:60],flush=True)
    print([(score,d,len(m))for score,d,s,m in choose()])
