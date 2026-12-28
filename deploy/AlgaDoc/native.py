"""Fetch the platform missing shared library from the public conda-forge build."""
import io,tarfile,json,requests,hashlib,zipfile
from pathlib import Path
import zstandard
base=Path(__file__).resolve().parent/'lib'
base.mkdir(exist_ok=True)
files=requests.get('https://api.anaconda.org/package/conda-forge/libexpat',timeout=30).json()['files']
details={}
for system,arch,tag in [('linux-64','amd64','hd2095e1_0'),('linux-aarch64','arm64','h4154aff_0')]:
    name=f'{system}/libexpat-2.11.0-{tag}.conda'
    expected=next(f for f in files if f['basename']==name)['sha256']
    src='https://conda.anaconda.org/conda-forge/'+name
    r=requests.get(src,timeout=45)
    r.raise_for_status()
    assert hashlib.sha256(r.content).hexdigest()==expected
    details[arch]=[src,expected]
    z=zipfile.ZipFile(io.BytesIO(r.content))
    for key in z.namelist():
        if not key.endswith('tar.zst'):continue
        stream=zstandard.ZstdDecompressor().stream_reader(z.open(key))
        with tarfile.open(fileobj=stream,mode='r|') as t:
            for entry in t:
                if not entry.isfile():continue
                if entry.name.startswith('lib/libexpat.so.1.'):
                    (base/f'libexpat-{arch}.so.1').write_bytes(t.extractfile(entry).read())
                if entry.name.startswith('info/licenses/'):
                    (base/'EXPAT-LICENSE').write_bytes(t.extractfile(entry).read())
(base/'sources.json').write_text(json.dumps(details,indent=2))
