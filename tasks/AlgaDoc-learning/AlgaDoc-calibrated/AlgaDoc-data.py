"""Pinned offline sources. GLCD inputs, validation outcomes and forecasts are separate."""
from pathlib import Path
import csv,datetime as dt,hashlib,json,io,os,sys,zipfile,runpy,math,gzip
import numpy as np
here=Path(__file__).resolve().parent
ev=here.parent/'AlgaDoc-evaluation'
tmp=Path.home()/'.cache/algadoc/parallel/AlgaDoc-learning/AlgaDoc-calibrated'
assert tmp==Path(os.environ['TMPDIR']) and here.name=='AlgaDoc-calibrated'
assert all(os.environ[k]=='1' for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','VECLIB_MAXIMUM_THREADS','PYTHONDONTWRITEBYTECODE'))
def file(name):return here/('AlgaDoc-'+name)
def sha(path):
    with Path(path).open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def source(name):return {k:v for k,v in runpy.run_path(str(file(name+'.py'))).items()if not k.startswith('__')}
def save(name,raw):
    p=tmp/('AlgaDoc-'+name)
    p.write_bytes(raw)
    p.replace(here/p.name)
def write(name,doc):save(name+'.json',(json.dumps(doc,sort_keys=True,ensure_ascii=False,allow_nan=False,indent=1)+'\n').encode())
def read_json(name):return json.loads(file(name+'.json').read_text())
def table(name,rows):
    s=io.StringIO()
    w=csv.DictWriter(s,fieldnames=list(rows[0]),lineterminator='\n')
    w.writeheader();w.writerows(rows)
    save(name+'.csv',s.getvalue().encode())
def csvrows(p):
    with p.open(encoding='utf-8-sig')as f:return list(csv.DictReader(f))
def npz(name,**arrays):
    b=io.BytesIO();np.savez_compressed(b,**arrays)
    save(name+'.npz',b.getvalue())
def date(d):return dt.date(2000,1,1)+dt.timedelta(days=int(d))
def iso(d):return date(d).isoformat()
apply=source('apply')
day,GAP,PRODUCT,NAMES=map(apply.get,['day','GAP','PRODUCT','NAMES'])
today=day('2026-12-28')
anniversary=day('2023-12-28')
assert sha(ev/'AlgaDoc-inputs.json')=='afab6f21df9a1ca43f84aff23bbacd8c662597996a7be9f0ae5eb90a35b5de64'
settings=json.loads((ev/'AlgaDoc-inputs.json').read_text())
snap=zipfile.ZipFile(tmp.parent/'AlgaDoc-evaluation/AlgaDoc-frozen.zip')
def pinned(name):
    raw=snap.read(name)
    assert hashlib.sha256(raw).hexdigest()==settings['sha256'][name]
    return raw
glcd=zipfile.ZipFile(io.BytesIO(pinned('GLCD.zip')))
meta=json.loads(pinned('batch-geo.json'))|json.loads(gzip.decompress(pinned('more-lakes.json.gz')))|json.loads(pinned('lakes.json'))
ids=sorted(map(int,glcd.namelist()))
external=list(range(1001,1101))
assert len(ids)==586 and not set(ids)&set(external)
def spatial(i):
    y,x=meta[str(i)][:2]
    a,b=int((y+90)//5),int((x+180)//5)
    return 100*a+b,int(hashlib.sha256(f'{a}:{b}'.encode()).hexdigest()[:8],16)%5==0
regular=[i for i in ids if not spatial(i)[1]]
geo=[i for i in ids if spatial(i)[1]]
def tiles(group):return {spatial(i)[0]for i in group}
assert not tiles(geo)&tiles(regular) and not tiles(ids)&tiles(external)
def read(i,through):
    if i in external:
        with np.load(io.BytesIO(pinned(f'batch/{i}.npz')),allow_pickle=False)as a:
            raw=a['days'].astype(float)
        raw=raw[raw[:,0]<=through]
        base=raw[raw[:,0]<day('2017-01-01'),3]
        if not len(base):return np.empty((0,3))
        n=max(3,math.ceil(np.percentile(base,95)/10))
        data=raw[raw[:,3]>=n,:3].round(5).astype('<f4').astype(float)
    else:
        a=np.frombuffer(glcd.read(str(i)),'<f4').reshape(3,-1)
        data=a[:,:a[0].searchsorted(int(through),'right')].T.astype(float)
    assert np.all(np.diff(data[:,0])>0)and (not len(data)or data[-1,0]<=through)
    return data
def annual(first,last,h):
    t=np.arange(day('2017-01-01'),day(f'{last+1}-01-01')-h-6,7)
    t=t[t>=day(f'{first}-01-01')]
    assert max(t+h+6)<day(f'{last+1}-01-01')
    return t
def outcomes(a,t,h):
    n=a[:,0].searchsorted(t+h+7)-a[:,0].searchsorted(t+h)
    m=np.full(len(t),np.nan)
    if len(a):
        lo=a[:,0].searchsorted(t+h)
        v=np.sort(np.where(np.arange(7)<n[:,None],a[np.minimum(lo[:,None]+np.arange(7),len(a)-1),1],np.inf))
        j=np.flatnonzero(n>0)
        m[j]=(v[j,(n[j]-1)//2]+v[j,n[j]//2])/2
    return m,n
def commitments():
    names=['protocol.md','apply.py','data.py','train.py','predict.py','evaluate.py','metrics.py','seal.py']
    return dict(files={k:sha(file(k)) for k in names},source_sha=sha(ev/'AlgaDoc-inputs.json'),
                glcd_sha=settings['sha256']['GLCD.zip'],ids=len(ids),regular=len(regular),reserved=len(geo),
                regular_tiles=len(tiles(regular)),reserved_tiles=len(tiles(geo)),external=len(external),external_tiles=len(tiles(external)))
def locked():
    assert read_json('seal')['commitments']==commitments(),'Protocol, model or scoring code changed'
def fitted():
    locked()
    s=read_json('fit')
    assert s['seal']==sha(file('seal.json'))
    assert all(sha(file(k))==v for k,v in s['sha256'].items())
def frozen():
    fitted()
    s=read_json('predicted')
    assert s['fit']==sha(file('fit.json'))and s['forecasts']==sha(file('forecasts.npz'))
