"""AlgaDoc. Pin the two local archives and a separate GLCD batch. Offline only."""
import hashlib,json,zipfile,io,datetime,os,sys,csv,gzip
from pathlib import Path
here=Path(__file__).resolve().parent
root=here.parents[2]
module=root/'modules/outlook'
research=Path.home()/'.cache/algadoc/research'
tmp=Path.home()/'.cache/algadoc/parallel/AlgaDoc-learning/AlgaDoc-evaluation'
assert Path(os.environ['TMPDIR'])==tmp
assert all(os.environ[k]=='1' for k in ('OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS','VECLIB_MAXIMUM_THREADS','PYTHONDONTWRITEBYTECODE'))
manifest=here/'AlgaDoc-inputs.json'
snap=tmp/'AlgaDoc-frozen.zip'
def sha(data):return hashlib.sha256(data).hexdigest()
def write(name,raw):
    file=tmp/('AlgaDoc-'+name)
    file.write_bytes(raw)
    file.replace(here/file.name)
def text(obj):return (json.dumps(obj,sort_keys=True,ensure_ascii=False,allow_nan=False,indent=1)+'\n').encode()
def verify():
    src=json.loads(manifest.read_bytes())
    with zipfile.ZipFile(snap) as z:
        assert {k:sha(z.read(k)) for k in z.namelist()}==src['sha256']
    return src
def freeze():
    if snap.exists():
        print('Pinned',verify()['captured_utc'])
        return
    entries={}
    def add(path,key=None):
        p=path.read_bytes()
        entries[key or path.name]=p
        return p
    for file in ('GLCD.zip','water.zip','lakes.json','more-lakes.json.gz','outlook.csv','GLCD-validation.json','GLCD-archive.json.gz','benchmarks.json','measurements.zip','observation-audit.json','anomalies.json'):
        add(module/'data'/('AlgaDoc-'+file),file)
    for file in ('features','modelfeatures','sources','archive','prepare','forecast','secondary','modstudy','validation','fresh','modis','season_check','score'):
        add(module/(file+'.py'),'code/'+file+'.py')
    c=json.loads(add(research/'zenCCI'))
    g=json.loads(add(research/'zenMOD2'))
    stamp=json.loads(add(research/'processed-1001.json'))
    assert any([f['key'],f['checksum'],f['size']]==stamp for f in g['files'])
    assert [c['id'],g['id']]==[20347115,22912781]
    keys=set(zipfile.ZipFile(io.BytesIO(entries['GLCD.zip'])).namelist())
    assert keys==set(json.loads(gzip.decompress(entries['GLCD-archive.json.gz'])))
    batch={str(i) for i in range(1001,1101)}
    assert not keys & batch
    for i in sorted(batch,key=int): add(research/'modis'/(i+'.npz'),'batch/'+i+'.npz')
    meta=json.loads((research/'extra-geometry.json').read_bytes())
    entries['batch-geo.json']=text({i:meta[i]['meta'] for i in batch if i in meta})
    assert batch <= (set(meta)|set(json.loads(entries['lakes.json'])))
    rows=list(csv.DictReader(io.StringIO(entries['outlook.csv'].decode('utf-8-sig'))))
    assert {r['issue_UTC'] for r in rows}=={'2026-12-28'}
    assert len({r['hydrolakes'] for r in rows})==len(rows) and keys<={r['hydrolakes'] for r in rows}
    src={'captured_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
         'sha256':{k:sha(v)for k,v in entries.items()},'issue':'2026-12-28','catalogue':len(rows),'glcd':len(keys),
         'extra':len(batch),'releases':{m['doi']:m['metadata']['publication_date'] for m in (g,c)}}
    if manifest.exists():
        original=json.loads(manifest.read_bytes())
        assert src['sha256']==original['sha256'],'Reuse pinned snapshot. Shared inputs have changed.'
    local=tmp/'AlgaDoc-frozen.tmp'
    with zipfile.ZipFile(local,'w',zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        for k,v in entries.items():z.writestr(k,v)
    local.replace(snap)
    if not manifest.exists():write('inputs.json',text(src))
    print(verify()['captured_utc'],len(rows),len(keys),len(batch),snap.stat().st_size)
if __name__=='__main__':freeze()
