"""Independently verify and freeze the local HydroLAKES subset of GLCD250-MOD Part 3."""
import hashlib,io,json,math,re,zipfile
import numpy as np
from .archive import day,iso,DATA,CACHE
from .forecast import read

ROOT=CACHE.parent/'parallel/AlgaDoc-global3'
READY=ROOT/'ready'
SOURCE=DATA.parent/'reference/AlgaDoc-GLCD3.zip'
DOI='10.5281/zenodo.22913019'

def validate(i,content,entry,archive):
    assert i.isdigit() and str(int(i))==i and 2001<=int(i)<=1427688
    m=re.fullmatch(r'(\d{7})-(\d{7})\.tar\.zst',entry['archive'])
    assert m and int(m[1])<=int(i)<=int(m[2]) and entry['archive'] in archive
    assert hashlib.sha256(content).hexdigest()==entry['sha256']
    with np.load(io.BytesIO(content),allow_pickle=False) as z:
        assert set(z.files)=={'days','n'}
        data=z['days']
        assert data.dtype==np.dtype('f4') and data.shape==(entry['days'],4)
        assert np.isfinite(data).all() and np.all(np.diff(data[:,0])>0)
        assert day('2000-02-24')<=data[0,0]<=data[-1,0]<=day('2024-12-31')
        assert (data[:,[0,3]]%1==0).all() and (data[:,1:]>=0).all()
        n=int(z['n'])
        assert n==entry['pixels'] and data[:,3].min()>=3 and data[:,3].max()<=n
        base=data[data[:,0]<day('2017-01-01'),3]
        assert len(base)>0
        d=data[data[:,3]>=max(3,math.ceil(np.percentile(base,95)/10)),0]
        assert len(d)>=60 and iso(d[-1])==entry['last'] and (d>=day('2023-01-01')).sum()==entry['recent']>0
        return len(d)

def freeze():
    path=READY/'AlgaDoc-manifest.json'
    if not path.exists():return
    manifest=json.loads(path.read_bytes())
    assert manifest['schema']=='AlgaDoc-GLCD3/1' and manifest['doi']==DOI
    zmeta=json.loads((ROOT/'AlgaDoc-zen3.json').read_bytes())
    assert zmeta['doi']==DOI and zmeta['metadata']['license']['id']=='cc-by-4.0'
    items={r['key']:r for r in zmeta['files']}
    for key,a in manifest['archives'].items():
        assert a['bytes']==items[key]['size'] and 'md5:'+a['md5']==items[key]['checksum']
    sites=set(read('lakes'))|set(read('field-index'))|set(read('optical-sites'))
    valid={i:v for i,v in manifest['files'].items() if i in sites}
    if not valid:return
    if SOURCE.exists():
        with zipfile.ZipFile(SOURCE)as old:
            prior=json.loads(old.read('AlgaDoc-manifest.json'))['files']
            assert all(valid.get(i)==r for i,r in prior.items()),'Would drop or change verified history'
    reviewed=dict(schema=manifest['schema'],doi=DOI,archives=manifest['archives'],files=valid,
                  credit='S. Yang, H. Lee, T. Kim, Y. Cha, University of Seoul, CC BY 4.0. Daily lake statistics derived by AlgaDoc.')
    tmp=SOURCE.with_suffix('.part')
    n=0
    with zipfile.ZipFile(tmp,'w')as z:
        z.writestr(zipfile.ZipInfo('AlgaDoc-manifest.json'),json.dumps(reviewed,sort_keys=True).encode())
        for i,entry in sorted(valid.items()):
            raw=(READY/f'{i}.npz').read_bytes()
            n+=validate(i,raw,entry,reviewed['archives'])
            z.writestr(zipfile.ZipInfo(i+'.npz'),raw)
    assert tmp.stat().st_size<95_000_000
    tmp.replace(SOURCE)
    print('verified',len(valid),n,'outside catalogue',len(manifest['files'])-len(valid))

def load_days():
    if not SOURCE.exists():return
    with zipfile.ZipFile(SOURCE)as z:
        meta=json.loads(z.read('AlgaDoc-manifest.json'))
        assert meta['doi']==DOI
        for i,r in meta['files'].items():
            raw=z.read(i+'.npz')
            assert hashlib.sha256(raw).hexdigest()==r['sha256']
            with np.load(io.BytesIO(raw),allow_pickle=False)as obj:
                yield i,obj['days'].astype(float),int(obj['n'])
if __name__=='__main__':freeze()
