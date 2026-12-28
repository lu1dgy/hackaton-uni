"""GLCD250-MOD, archive 2. Keep estimates separate by algorithm and calendar day."""
from .archive import DATA,CACHE,day,iso,load
import hashlib,tarfile,json,zipfile,tempfile,re,shutil,sys
import numpy as np
import requests

RECORD='https://zenodo.org/api/records/22912781'
RANGES=(1401,1701,1801,1901)
def download(first):
    metadata=requests.get(RECORD,timeout=35)
    metadata.raise_for_status()
    key=f'{first:07}-{first+99:07}.tar.zst'
    item=next(f for f in metadata.json()['files'] if f['key']==key)
    path=CACHE/key
    if not path.exists():
        tmp=path.with_suffix('.download')
        with requests.get(item['links']['self'],timeout=120,stream=True) as resp, tmp.open('wb') as out:
            resp.raise_for_status()
            shutil.copyfileobj(resp.raw,out,length=1<<20)
        tmp.replace(path)
    with path.open('rb') as f:
        if hashlib.file_digest(f,'md5').hexdigest()!=item['checksum'].split(':')[1]:raise ValueError('MODIS checksum')
    return path

def reduce_nc(file):
    import h5py
    with h5py.File(file,'r') as f:
        t=f['time'][:]
        assert np.array_equal(t,np.arange(9078))
        a=f['chlor_a']
        assert a.shape[0]==len(t) and a.attrs['_FillValue'][0]==-999
        # Count the union of ever-observed pixels as a diagnostic only, not a model input.
        footprint=np.zeros(a.shape[1:],dtype=bool)
        chunks=[]
        block=min(128,max(1,int(4_000_000//np.prod(a.shape[1:]))))
        for j in range(0,len(t),block):
            z=a[j:j+block].astype(float)
            ok=(z>=0)&np.isfinite(z)
            footprint|=ok.any(axis=0)
            count=ok.sum(axis=(1,2))
            z[~ok]=0
            mean=z.sum(axis=(1,2))/np.maximum(1,count)
            sd=np.sqrt(np.maximum(0,(z*z).sum(axis=(1,2))/np.maximum(1,count)-mean**2))
            chunks.append(np.stack([t[j:j+block]+day('2000-02-24'),mean,sd,count],axis=1))
        daily=np.concatenate(chunks)
        return daily[daily[:,3]>=3],int(footprint.sum())

def ingest(path):
    import zstandard
    dest=CACHE/'modis'
    dest.mkdir(exist_ok=True)
    with path.open('rb') as src,zstandard.ZstdDecompressor().stream_reader(src) as stream,tarfile.open(fileobj=stream,mode='r|') as tf:
        for member in tf:
            m=re.search(r'GLCD250-MOD_(\d{7})\.nc$',member.name)
            if not member.isfile() or not m:continue
            i=int(m[1])
            name=dest/f'{i}.npz'
            if name.exists():continue
            with tempfile.TemporaryFile() as file:
                shutil.copyfileobj(tf.extractfile(member),file)
                file.seek(0)
                a,n=reduce_nc(file)
            np.savez_compressed(name,days=a.astype('f4'),n=n)
            print(i,len(a),int((a[:,0]>=day('2023-01-01')).sum()))

if __name__=='__main__':
    for first in map(int,sys.argv[1:]):ingest(download(first))
