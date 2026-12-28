"""Serial replayable OLCI WFR checks at true sampling locations, never station centroids."""
from pathlib import Path
import io,json,csv,gzip,sys,runpy,time,math,fcntl,hashlib,datetime as dt,collections,contextlib
import shapely,requests
R=Path(__file__).resolve().parent
V=runpy.run_path(str(R/'AlgaDoc-v3-fetch.py'));C=V['C'];path=V['path']
O=runpy.run_path(str(R/'AlgaDoc-granules.py'))
from modules.outlook.thermal import sas
from modules.outlook.olci import HOST
def ledger():
    return {r['key']:r for r in map(json.loads,path('transfer.jsonl').read_text().splitlines()) if r.get('sha256')}
class Ranges(O['Cache']):
    def get(self,url,headers,**kwargs):
        clean=url.split('?')[0]
        key=self.keys[clean];part=headers['Range'].split('=')[1]
        start,end=map(int,part.split('-'))
        assert 0<end-start+1<=4_000_000
        label='v3-cell-'+self.tag+'-'+key+'-'+part+'.bin'
        dest=path(label)
        if dest.exists():
            b=dest.read_bytes();rec=ledger()[label]
            assert rec['url']==clean and rec['sha256']==hashlib.sha256(b).hexdigest()
            result=requests.Response();result.status_code=206;result._content=b
            return result
        if '--fetch' not in sys.argv:raise FileNotFoundError(label)
        if disk()+end-start+1>311_000_000:raise ValueError('disk budget')
        with path('network.lock').open('a')as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            return self.retrieve(clean+'?'+sas(HOST),headers,clean,label,part,start,end,dest,path('transfer.jsonl'),timeout=(8,40),allow_redirects=False)
def disk():return sum(f.stat().st_size for f in C.iterdir() if f.is_file())
extract=O['extract']
extract.__globals__.update(Cache=Ranges,RangeFile=O['OfflineRangeFile'])
def ch_rows():
    with gzip.open(R/'AlgaDoc-global'/'AlgaDoc-field.csv.gz','rt')as f:
        old=next(x for x in csv.DictReader(f)if x['source_record'].startswith('2694617/'))
    X=[dict(old,profile='2694617')]
    for r in V['targets']():
        profile=str(r['id'])
        X.append(dict(old,profile=profile,id='EPFL:'+profile,date=r['mindatetime'][:10]))
    return X
def swiss_candidates():
    rows=ch_rows();xy=shapely.Point(float(rows[0]['lon']),float(rows[0]['lat']))
    by=collections.defaultdict(list)
    for r in rows:by[r['date']].append(r)
    meta=[]
    for p in sorted(C.glob('AlgaDoc-v3-scenes-*.json')):
        for item in json.loads(p.read_bytes())['features']:
            d=item['properties']['datetime'][:10];cl=item['properties']['eo:cloud_cover']
            if d in by and shapely.geometry.shape(item['geometry']).contains(xy):
                meta.append((-1 if d=='2023-09-09' else cl,d,item['id'],by[d]))
    seen=set()
    for v in sorted(meta):
        if v[1]in seen:continue
        seen.add(v[1]);yield v
def runjob(scene,rows,replay=False):
    dest=path('v3-raw-'+scene+'.json')
    if dest.exists()and not replay:return
    key='v2-item-'+scene+'.json' if path('v2-item-'+scene+'.json').exists() else 'v3-item-'+scene+'.json'
    if not path(key).exists() and '--fetch' in sys.argv:
        V['get'](key,'https://planetarycomputer.microsoft.com/api/stac/v1/collections/sentinel-3-olci-wfr-l2-netcdf/items/'+scene,300000)
    item=V['earlier'](key)
    assert item['id']==scene
    with contextlib.redirect_stdout(io.StringIO()):cells=extract(item,rows)
    b=json.dumps(cells,ensure_ascii=False,allow_nan=False).encode()
    if dest.exists():assert b==dest.read_bytes()
    else:
        t=dest.with_suffix('.part');t.write_bytes(b);t.replace(dest)
    print(scene,len(cells),sum(r['valid'][1][1]for r in cells),disk(),flush=True)
def run():
    replay='--fetch' not in sys.argv
    if '--fi'in sys.argv:
        v=runpy.run_path(str(R/'AlgaDoc-v3-fi.py'))
        jobs=v['choose']()
    else:jobs=swiss_candidates()
    n=0;failed=0
    for score,day,scene,rows in jobs:
        done=path('v3-raw-'+scene+'.json').exists()
        if replay and not done:continue
        if not replay:
            if disk()>293_000_000 or n>=int(sys.argv[sys.argv.index('--fetch')+1]):break
            n+=1
            if done:continue
        try:runjob(scene,rows,replay)
        except Exception as e:
            if replay:raise
            print(scene,type(e).__name__,flush=True)
            failed+=1
            if failed>=3:break
if __name__=='__main__':run()
