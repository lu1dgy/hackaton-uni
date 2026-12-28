"""Read ONLY the two matched lake windows from the existing local archive."""
import os,hashlib,tarfile,zstandard,h5py,json,numpy as np,datetime as dt,tempfile
from pathlib import Path
C=Path.home()/'.cache/algadoc/parallel/AlgaDoc-field'
R=Path.home()/'.cache/algadoc/research'
name='0001401-0001500.tar.zst'
source=R/name
meta=json.loads((C/'AlgaDoc-satmeta.json').read_bytes())
digest=next(x['checksum']for x in meta['files'] if x['key']==name)
def extract():
    targets={'1430':['2023-11-01'],'1479':['2023-11-24','2023-11-25']}
    outputs={}
    with source.open('rb') as f:
        assert 'md5:'+hashlib.file_digest(f,'md5').hexdigest()==digest
    with source.open('rb') as f,zstandard.ZstdDecompressor().stream_reader(f) as r,tarfile.open(fileobj=r,mode='r|') as tar:
        for obj in tar:
            match=next((k for k in targets if obj.name.endswith(f'GLCD250-MOD_{int(k):07}.nc')),None)
            if not match:continue
            with tempfile.TemporaryFile(dir=C,prefix='AlgaDoc-glcd-') as tf:
                import shutil
                shutil.copyfileobj(tar.extractfile(obj),tf,1024*512)
                with h5py.File(tf,'r') as nc:
                    print(match,list(nc),[(x,nc[x].shape) for x in nc.keys()][:8],flush=True)
                    print('time',str(dict(nc['time'].attrs))[:340])
                    arrays={}
                    for k in list(nc):
                        if k.startswith(('XDim','YDim')):
                            arrays[k]=nc[k][:]
                            print(k,arrays[k].shape,arrays[k].ravel()[:3],str(nc[k].attrs.get('units')))
                    print(str(dict(nc["MODIS_Sinusoidal_Tiling_System"].attrs))[:420])
                    assert np.array_equal(nc['time'][:],np.arange(9078))
                    for date in targets[match]:
                        idx=(dt.date.fromisoformat(date)-dt.date(2000,2,24)).days
                        arrays[date]=nc['chlor_a'][idx].astype(float)
                        print(date,np.mean(arrays[date][arrays[date]>=0]))
                    np.savez_compressed(C/('AlgaDoc-GLCD-'+match+'.npz'),**arrays)
            outputs[match]=True
            if len(outputs)==2:break
    assert set(outputs)==set(targets)
if __name__=='__main__':extract()
