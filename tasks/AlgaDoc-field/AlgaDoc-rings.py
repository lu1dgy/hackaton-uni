from pathlib import Path
import runpy,json,hashlib,sys,os,math,gzip,csv
from urllib.parse import urlencode
from collections import defaultdict,Counter
ROOT=Path(os.environ.get("T") or Path(__file__).resolve().parent)
G=runpy.run_path(str(ROOT/'AlgaDoc-geo.py'))
F=G['F']
C=F['C']
I=runpy.run_path(str(ROOT/'AlgaDoc-import.py'))
def raw(key):return C/('AlgaDoc-'+key)
def coord(r):return float(r['lon']),float(r['lat'])
def event_data(rows,read):
    events=json.loads(read("v2-fi-ev-00.json"))
    assert 'odata.nextLink' not in events
    reg={str(x['Naytteenotto_Id']):x for x in events['value']}
    assert len(reg)==len(events['value'])
    coords={}
    for r in rows:
        if r['country']!='Finland':continue
        ev=reg.get(r['source_record'].split('/')[0])
        if not ev:continue
        assert ev['Koordsto']=='ET' and r['station']=='VESLA:'+str(ev['Paikka_Id'])
        assert ev['Aika']==r['date']+'T'+(r['time_local'][:8] or '00:00:00')
        coords[r['id']]=float(ev['KoordErLong']),float(ev['KoordErLat'])
    return coords
def qfile(q,tag):
    url=G['HYDRO']+'?'+urlencode(q)
    assert len(url)<2080
    key='v2-'+tag+'-'+hashlib.sha256(url.encode()).hexdigest()[:12]+'.json'
    return key,url
def areas(rows):
    pts=sorted(set(coord(r)for r in rows if r['country']=='Finland' and r['spatial_status']=='shore_uncertain'),key=lambda p:(int(p[1]*3),int(p[0]*2),p))
    for i in range(0,len(pts),42):
        group=pts[i:i+42]
        q=dict(geometry=json.dumps({'points':group},separators=(',',':')),geometryType='esriGeometryMultipoint',distance=250,units='esriSRUnit_Meter',spatialRel='esriSpatialRelIntersects',inSR=4326,f='json',outSR=4326,outFields='Hylak_id',returnGeometry='false')
        yield group,qfile(q,'buffer')
def ids(data):
    d=json.loads(data)
    assert not d.get('exceededTransferLimit') and d.get('features') is not None,str(d)[:125]
    return {str(f['attributes']['Hylak_id']) for f in d['features']}
def missing(lakes):
    li=sorted(lakes,key=int)
    for ix in range(0,len(li),40):
        part=li[ix:ix+40]
        q=dict(where='Hylak_id IN ('+','.join(part)+')',f='json',outSR=4326,outFields='Hylak_id,Lake_name,Country,Lake_area',returnGeometry='true')
        yield part,qfile(q,'missing')
def known(rows,read):
    files={}
    for g in sorted(set(r['geometry_file']for r in rows if r['country']=='Finland')):
        for i in ids(read(g)):files.setdefault(i,g)
    return files
def download():
    rows=list(I['read']('unlinked.csv.gz'))
    read=lambda k:raw(k).read_bytes()
    ev=event_data(rows,read)
    xy=sorted(set(ev.values()))
    for i in range(0,len(xy),42):G['geometry'](xy[i:i+42],'event')
    print(len(ev),len(xy),flush=True)
    files=known(rows+list(I['read']('field.csv.gz')),read)
    all_ids=set()
    for ix,(pts,(key,url)) in enumerate(areas(rows)):
        hs=ids(F['get'](key,url).read_bytes())
        assert hs
        all_ids|=hs
        print(ix,len(hs),len(all_ids),len(all_ids-set(files)),flush=True)
    for part,(key,url) in missing(all_ids-set(files)):
        assert ids(F['get'](key,url,45_000_000).read_bytes())==set(part)
        print(key,len(part),flush=True)
if __name__=='__main__':download()
