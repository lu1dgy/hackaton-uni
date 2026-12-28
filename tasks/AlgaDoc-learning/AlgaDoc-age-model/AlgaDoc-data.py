"""AlgaDoc. Local read-only source and atomic writes in this task only."""
from pathlib import Path
import csv,datetime as dt,hashlib,json,io,os,sys,zipfile,runpy,math
import numpy as np

here=Path(__file__).resolve().parent
ev=here.parent/'AlgaDoc-evaluation'
tmp=Path.home()/'.cache/algadoc/parallel/AlgaDoc-learning/AlgaDoc-age-model'
assert tmp==Path(os.environ['TMPDIR']) and here.name=='AlgaDoc-age-model'
assert all(os.environ[k]=='1' for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','VECLIB_MAXIMUM_THREADS','PYTHONDONTWRITEBYTECODE'))
def sha(path):
    with Path(path).open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def source(name):
    a=runpy.run_path(str(here/('AlgaDoc-'+name+'.py')))
    return {k:v for k,v in a.items()if not k.startswith('__')}
def save(name,raw):
    p=tmp/('AlgaDoc-'+name)
    p.write_bytes(raw)
    p.replace(here/p.name)
def write(name,doc):
    save(name+'.json',(json.dumps(doc,sort_keys=True,ensure_ascii=False,allow_nan=False,indent=1)+'\n').encode())
def table(name,rows):
    s=io.StringIO()
    w=csv.DictWriter(s,fieldnames=list(rows[0]),lineterminator='\n')
    w.writeheader();w.writerows(rows)
    save(name+'.csv',s.getvalue().encode())
def csvrows(p):
    with p.open(encoding='utf-8-sig')as f:return list(csv.DictReader(f))
def npz(name,**arrays):
    b=io.BytesIO()
    np.savez_compressed(b,**arrays)
    save(name+'.npz',b.getvalue())
def file(name):return here/('AlgaDoc-'+name)
def day(s):return (dt.date.fromisoformat(s)-dt.date(2000,1,1)).days
def date(d):return dt.date(2000,1,1)+dt.timedelta(days=int(d))
def iso(d):return date(d).isoformat()
assert sha(ev/'AlgaDoc-inputs.json')=='afab6f21df9a1ca43f84aff23bbacd8c662597996a7be9f0ae5eb90a35b5de64'
settings=json.loads((ev/'AlgaDoc-inputs.json').read_text())
snap=zipfile.ZipFile(tmp.parent/'AlgaDoc-evaluation/AlgaDoc-frozen.zip')
def pinned(name):
    raw=snap.read(name)
    assert hashlib.sha256(raw).hexdigest()==settings['sha256'][name]
    return raw
water=zipfile.ZipFile(io.BytesIO(pinned('water.zip')))
meta=json.loads(pinned('lakes.json'))
ids=sorted(map(int,meta))
assert len(ids)==5551
def spatial(i):
    y,x=meta[str(i)][:2]
    a,b=int((y+90)//5),int((x+180)//5)
    return 100*a+b,int(hashlib.sha256(f'{a}:{b}'.encode()).hexdigest()[:8],16)%5==0
def read(i,through):
    # Decode only the prefix requested, including the last permitted date.
    if str(i) not in water.NameToInfo:return np.empty((0,2))
    v=np.frombuffer(water.read(str(i)),dtype='<i4').reshape(10,-1)
    j=v[0].searchsorted(int(through)*10,side='right')
    a=v[:2,:j].T/10.
    assert np.all(np.diff(a[:,0])>0) and (not len(a)or a[-1,0]<=through)
    return a
refend=day('2016-12-31')
GAP=1458
today=day('2026-12-28')
anniversary=day('2021-12-28')
def dates(h):
    t=np.arange(day('2017-01-01'),day('2023-01-01')-h-6,7)
    return t[t>=day('2021-01-01')]
def freeze(t):return np.array([day(f'{date(d).year-4}-12-31') for d in t])
def expected():
    return {'calendar':'2f1f08f6c5f255e8f92dc707a37ca547a6ddd60aea8cc2806ff459ed9ecbf63c',
            'current':'3be7dd018489c63711bb0fed74797ca1fb4d4683976dca0242a8a474c7ba6798'}
def check_prior():
    assert sha(ev/'AlgaDoc-calendar.npz')==expected()['calendar']
    assert sha(ev/'AlgaDoc-current.csv')==expected()['current']
def commitments():
    names=['protocol.md','candidate.py','data.py','design.py','predict.py','score.py','seal.py','design.json']
    return dict(code={k:sha(file(k))for k in names},source={k:settings['sha256'][k]for k in ('water.zip','lakes.json','code/features.py','code/prepare.py')},previous=expected())
def locked():
    assert json.loads(file('seal.json').read_text())['commitments']==commitments(),'Method diverges from its pre-evaluation snapshot'
