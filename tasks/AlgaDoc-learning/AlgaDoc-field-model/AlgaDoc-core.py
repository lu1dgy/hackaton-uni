"""AlgaDoc, Finnish VESLA. Exact station × laboratory method × depth series. Offline."""
from pathlib import Path
import sys,os,json,csv,io,zipfile,hashlib,datetime as dt,runpy,math
from collections import Counter,defaultdict
import numpy as np
here=Path(__file__).resolve().parent
tmp=Path.home()/'.cache/algadoc/parallel/AlgaDoc-learning/AlgaDoc-field-model'
assert tmp==Path(os.environ['TMPDIR']) and here.name=='AlgaDoc-field-model'
assert all(os.environ[k]=='1' for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','VECLIB_MAXIMUM_THREADS','PYTHONDONTWRITEBYTECODE'))
def file(name):return here/('AlgaDoc-'+name)
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def source(name):return {k:v for k,v in runpy.run_path(str(file(name+'.py'))).items() if not k.startswith('__')}
def save(name,b):
    p=tmp/('AlgaDoc-'+name)
    p.write_bytes(b);p.replace(here/p.name)
def write(name,obj):save(name+'.json',(json.dumps(obj,allow_nan=False,sort_keys=True,indent=1,ensure_ascii=False)+'\n').encode())
def obj(name):return json.loads(file(name+'.json').read_text())
def table(name,rows):
    data=io.StringIO()
    w=csv.DictWriter(data,fieldnames=list(rows[0]),lineterminator='\n')
    w.writeheader();w.writerows(rows)
    save(name+'.csv',data.getvalue().encode())
def csvrows(name):return list(csv.DictReader(file(name+'.csv').open()))
def npz(name,**arrays):
    stream=io.BytesIO();np.savez_compressed(stream,**arrays)
    save(name+'.npz',stream.getvalue())
def day(s):return (dt.date.fromisoformat(s)-dt.date(2000,1,1)).days
def iso(d):return (dt.date(2000,1,1)+dt.timedelta(days=int(d))).isoformat()
def bounds(part):
    a,b={'train':('2023-01-01','2024-11-30'),'dev':('2025-01-01','2025-11-30'),'test':('2026-01-01','2026-12-28')}[part]
    return day(a),day(b)
def grid(part,h):
    a,b=bounds(part)
    return np.arange(a,b-h+1,dtype=np.int32)
METHODS={640:'CP;F3E12;SP (640)',521:'CP;E12;SP (521)'}
CODES={v:k for k,v in METHODS.items()}
SOURCE='Syke ja ELY-keskukset · VESLA'
pinned='d1ad3e91a1eebfdf2f99479a03b025d364f339dca42dde24e46cf5af154100c1'
archive=tmp/'AlgaDoc-frozen.zip'
if not archive.exists():
    raw=here.parents[2]/'modules/outlook/data/AlgaDoc-field-samples.zip'
    assert sha(raw)==pinned,'Retain the frozen copy if the live field import changes'
    p=tmp/'AlgaDoc-field.tmp'
    p.write_bytes(raw.read_bytes());p.replace(archive)
assert sha(archive)==pinned
def raw_rows():
    with zipfile.ZipFile(archive)as z:
        for i in z.namelist():
            for r in json.loads(z.read(i)):
                assert str(r['hylak_id'])==i
                yield r
def base(r):
    return r['country']=='Finland' and r['source']==SOURCE and r.get('station_kind')=='station' and r.get('spatial_status')=='within'
def chl(r):
    return base(r) and r['metric']=='chlorophyll'and r['unit']=='µg/L' and r['method']in CODES and r['flag']=='unflagged' and r['sampling']=='depth_interval' and float(r['depth_top_m'])==0. and float(r['depth_bottom_m'])==2. and np.isfinite(float(r['value'])) and float(r['value'])>0
def sdt(r):
    return base(r) and r['metric']=='secchi' and r['unit']=='m' and r['method']=='Secchi disk (SDT)' and r['sampling']=='disk' and np.isfinite(float(r['value']))and float(r['value'])>0
def sid(r):
    assert r['station'].startswith('VESLA:')
    return int(r['station'][6:])
def daily(records):
    # Only the same metric, ID, station, layer, laboratory protocol and day may be collapsed.
    vals=defaultdict(list)
    for r in records:vals[day(r['date'])].append(r)
    seq=[]
    for d,rr in sorted(vals.items()):
        stamp=[r.get('available_utc')or r.get('observed_by_utc') for r in rr]
        known=max(day(s[:10])for s in stamp)if all(stamp)else 32767
        seq.append([d,float(np.median([float(r['value'])for r in rr])),known,len(rr)])
    return np.array(seq,dtype=float).reshape(-1,4)
def load(through,training=False):
    positions={};cp=defaultdict(list);sd=defaultdict(list)
    for r in raw_rows():
        if day(r['date'])>through:continue
        if training and float(r['lat'])>=62:continue
        if not (chl(r) or sdt(r)):continue
        i=int(r['hylak_id']);s=sid(r)
        pt=(i,float(r['lat']),float(r['lon']))
        assert positions.setdefault(s,pt)==pt
        if r['metric']=='chlorophyll':cp[CODES[r['method']],i,s].append(r)
        else:sd[i,s].append(r)
    south={i for _,i,s in cp if positions[s][1]<62}
    north={i for _,i,s in cp if positions[s][1]>=62}
    groups={};block={}
    for key,records in sorted(cp.items()):
        code,i,s=key
        _,lat,lon=positions[s]
        role='time'if lat<62 else ('overlap' if i in south else 'geo')
        tile=block.setdefault((code,i,role),int(math.floor(lat))*1000+int(math.floor(lon)))
        groups[key]=dict(method=code,lake=i,station=s,lat=lat,lon=lon,split=role,block=tile,
                         water=daily(records),disk=daily(sd[i,s]))
    return groups
def commitments():
    names=['protocol.md','core.py','model.py','train.py','forecast.py','score.py','seal.py']
    return dict(archive=pinned,files={k:sha(file(k))for k in names})
def locked():assert obj('seal')['commitments']==commitments(),'Changed scientific protocol'
def fitted():
    locked();m=obj('fit')
    assert sha(file('seal.json'))==m['seal']
    for k,h in m['files'].items():assert sha(file(k))==h
def predicted():
    fitted();p=obj('predicted')
    assert sha(file('fit.json'))==p['fit'] and sha(file('forecasts.npz'))==p['forecasts']
