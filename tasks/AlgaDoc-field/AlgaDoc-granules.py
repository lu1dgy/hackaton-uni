"""AlgaDoc second pass. New official Sentinel-3 WFR point observations, independent of archived lake means."""
from pathlib import Path
import os,sys,hashlib,fcntl,json,runpy,time,math,csv,gzip,io,datetime as dt
import numpy as np,h5py,requests
ROOT=Path(__file__).resolve().parent
F=runpy.run_path(str(ROOT/'AlgaDoc-fetch.py'))
C=F['C']
sys.path.insert(0,str(ROOT.parents[1]))
from modules.outlook.olci import RangeFile,localize,BAD
class OfflineRangeFile(RangeFile):
    # Replay the exact saved HDF5 ranges without a token or network call.
    def readinto(self,b):
        lo=self.pos
        hi=min(self.size,lo+len(b))
        if hi<=lo:return 0
        for base,data in self.blocks:
            if base<=lo and base+len(data)>=hi:break
        else:
            base=max(0,min(lo,self.size-24576))
            end=min(self.size,max(base+24576,hi))
            response=self.session.get(self.href,headers={'Range':f'bytes={base}-{end-1}'})
            data=response.content
            assert len(data)==end-base
            self.blocks.append((base,data))
        b[:hi-lo]=data[lo-base:hi-base]
        self.pos=hi
        return hi-lo
class Cache:
    def __init__(self,assets,tag):
        self.tag=tag
        self.session=requests.Session()
        self.keys={v['href']:k for k,v in assets.items()}
    def get(self,url,headers,**kwargs):
        clean=url.split('?')[0];key=self.keys[clean]
        part=headers['Range'].split('=')[1]
        start,end=map(int,part.split('-'))
        assert 0<end-start+1<=4_000_000
        label='v2-olci-'+self.tag+'-'+key+'-'+part+'.bin'
        dest=C/('AlgaDoc-'+label)
        ledger=C/'AlgaDoc-transfer.jsonl'
        if dest.exists():
            b=dest.read_bytes()
            rec=next(r for r in map(json.loads,ledger.read_text().splitlines()) if r['key']==label)
            assert rec['url']==clean and rec['sha256']==hashlib.sha256(b).hexdigest()
            result=requests.Response();result.status_code=206;result._content=b
            return result
        if '--fetch' not in sys.argv:raise FileNotFoundError(dest)
        if sum(json.loads(x)['size'] for x in ledger.read_text().splitlines())>910_000_000:raise ValueError('budget')
        with (C/'AlgaDoc-network.lock').open('a')as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            return self.retrieve(url,headers,clean,label,part,start,end,dest,ledger,**kwargs)
    def retrieve(self,url,headers,clean,label,part,start,end,dest,ledger,**kwargs):
        time.sleep(.24)
        with self.session.get(url,headers=headers,stream=True,**kwargs) as r:
            if r.status_code!=206:raise ValueError(r.status_code)
            b=r.content
            assert r.headers['Content-Range'].startswith('bytes '+part+'/') and len(b)==end-start+1
            rec=dict(key=label,url=clean,range=part,sha256=hashlib.sha256(b).hexdigest(),size=len(b),status=206,
                fetched_utc=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'))
            with ledger.open('a') as f:f.write(json.dumps(rec)+'\n')
            tmp=dest.with_suffix('.part');tmp.write_bytes(b);tmp.replace(dest)
            return r

def extract(meta,r):
    tag=meta['id'].split('_')[0]+'-'+meta['id'].split('_')[4]
    assets=meta['assets']
    session=Cache(assets,tag)
    reader=RangeFile if '--fetch' in sys.argv else OfflineRangeFile
    def op(k):return h5py.File(reader(assets[k],session),'r')
    xs,ys=[np.array([float(x[k]) for x in r]) for k in ('lon','lat')]
    with op('tie-geo-coordinates') as f:
        lat,lon=[f[k][:]*float(f[k].attrs['scale_factor'][0]) for k in ('latitude','longitude')]
        sx=int(f.attrs['ac_subsampling_factor'][0])
    rr,cc,ok=localize(lat,lon,ys,xs,sx)
    print('tie',rr,cc,ok,flush=True)
    if not ok.any():return []
    r=[v for v,o in zip(r,ok) if o]
    rr,cc,ys,xs=rr[ok],cc[ok],ys[ok],xs[ok]
    cells={}
    with op('geo-coordinates') as f:
        for j,(y,x) in enumerate(zip(rr,cc)):
            lat,lon=[f[k][y-4:y+5,x-4:x+5]*float(f[k].attrs['scale_factor'][0]) for k in ('latitude','longitude')]
            dist=np.hypot((lon-xs[j])*math.cos(math.radians(ys[j])),lat-ys[j])*111200
            a,b=np.unravel_index(dist.argmin(),dist.shape)
            if min(a,b)<1 or max(a,b)>7:
                # A duplicated off-nadir geolocation may move the closest valid
                # cell outside the initial tie-point window. Re-read at full resolution.
                y,x=int(y)+int(a)-4,int(x)+int(b)-4
                lat,lon=[f[k][y-4:y+5,x-4:x+5]*float(f[k].attrs['scale_factor'][0]) for k in ('latitude','longitude')]
                dist=np.hypot((lon-xs[j])*math.cos(math.radians(ys[j])),lat-ys[j])*111200
                a,b=np.unravel_index(dist.argmin(),dist.shape)
                if min(a,b)<1 or max(a,b)>7:continue
            cells[j]=dict(hylak_id=r[j]['hylak_id'],station=r[j]['station'],field_id=r[j]['id'],scene=meta['id'],
                center_row=int(y+a-4),center_col=int(x+b-4),distance_m=round(float(dist[a,b]),2),
                lon=lon[a-1:a+2,b-1:b+2].tolist(),lat=lat[a-1:a+2,b-1:b+2].tolist())
    with op('time-coordinates') as f:
        var=f['time_stamp']
        assert b'2000-01-01' in var.attrs['units'] and b'microseconds' in var.attrs['units']
        for row in cells.values():
            t=dt.datetime(2000,1,1,tzinfo=dt.timezone.utc)+dt.timedelta(microseconds=int(var[row['center_row']]))
            row['utc']=t.isoformat()
    with op('wqsf') as f:
        ds=f['WQSF']
        flags={k:int(v) for k,v in zip(ds.attrs['flag_meanings'].decode().split(),ds.attrs['flag_masks'])}
        assert {'INVALID','CLOUD','WATER','INLAND_WATER','OCNN_FAIL'}<=flags.keys()
        bad=sum(v for k,v in flags.items() if k in BAD)
        for row in cells.values():
            y,x=row['center_row'],row['center_col']
            w=ds[y-1:y+2,x-1:x+2]
            good=((w&bad)==0)&(((w&flags['INLAND_WATER'])!=0)|(((w&flags['WATER'])!=0)&((w&flags['LAND'])==0)))
            row.update(valid=good.tolist(),qa=w.tolist(),flags_center=[k for k,v in flags.items() if int(w[1,1])&v])
    with op('chl-nn') as f:
        var=f['CHL_NN']
        assert var.attrs['units'].decode().lower().startswith('lg')
        for row in cells.values():
            y,x=row['center_row'],row['center_col']
            raw=var[y-1:y+2,x-1:x+2]
            v=10.**(raw*float(var.attrs['scale_factor'][0])+float(var.attrs['add_offset'][0]))
            ok=np.asarray(row['valid'])&(raw!=var.attrs['_FillValue'][0])&np.isfinite(v)
            row['valid']=ok.tolist()
            row['mg_m3']=np.where(ok,v,0).tolist()
            row['raw_chl']=raw.tolist()
    return list(cells.values())
def run():
    scenes=runpy.run_path(str(ROOT/'AlgaDoc-scenes.py'))
    groups=scenes['groups']()
    for date,rows in sorted(groups.items()):
        p=C/('AlgaDoc-v2-stac-'+date+'-'+rows[0]['country']+'.json')
        for item in json.loads(p.read_bytes())['features']:
            dest=C/('AlgaDoc-v2-cells-'+item['id']+'.json')
            print(item['id'],len(rows),flush=True)
            cells=extract(item,rows)
            print('total',len(cells),'valid',sum(bool(r['valid'][1][1]) for r in cells),flush=True)
            b=json.dumps(cells,ensure_ascii=False,allow_nan=False).encode()
            if dest.exists():assert dest.read_bytes()==b
            else:
                tmp=dest.with_suffix('.part')
                tmp.write_bytes(b);tmp.replace(dest)
if __name__=='__main__':run()
