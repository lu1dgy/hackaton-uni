"""Refresh compact scientific input groups while keeping all existing source paths.

Runs locally with the AlgaDoc Git LFS archives present. Always stage the result in
a new directory first. --install can replace only tracked LFS snapshots that match
the existing manifest, never working scientific data or unrelated archives.
"""
import argparse, gzip, io, json, os, runpy, shutil, subprocess, tarfile, tempfile
from pathlib import Path
m=runpy.run_path(str(Path(__file__).with_name('AlgaDoc-snapshot.py')))
ROOT,CACHE,ARCHIVE,MANIFEST=(m[k] for k in ('ROOT','CACHE','ARCHIVE','MANIFEST'))
GROUPS=('observations','training','weather','parallel')
OP='AlgaDoc-optical/'
PARALLEL=' '.join(OP+p for p in (
    'lakes/*/AlgaDoc-polygon.json','lakes/*/AlgaDoc-*.json.gz',
    'AlgaDoc-stage2/lakes/*/AlgaDoc-polygon.json','AlgaDoc-stage2/lakes/*/AlgaDoc-*.json.gz',
    'AlgaDoc-stage4/AlgaDoc-stations-*.json.gz','AlgaDoc-queue.json','AlgaDoc-transfer.json'))+"""
    AlgaDoc-field/AlgaDoc-*.tab AlgaDoc-field/AlgaDoc-*.csv AlgaDoc-field/AlgaDoc-*.json
    AlgaDoc-global3/ready/*.npz AlgaDoc-global3/ready/AlgaDoc-manifest.json AlgaDoc-global3/AlgaDoc-zen3.json"""
def git(*args):
    return subprocess.check_output(['git',*args],cwd=ROOT)


def current(group):
    base=CACHE/('parallel' if group=='parallel'else 'research')
    rules=PARALLEL if group=='parallel' else m['GROUPS'][group]
    good={}
    for pattern in rules.split():
        for p in base.glob(pattern):
            if not p.is_file() or p.name.startswith('.') or p.suffix in ('.tmp','.part','.lock','.header','.log'):continue
            if p.is_symlink() or not p.resolve().is_relative_to(base.resolve()):
                raise ValueError('Unexpected source path')
            good[p.relative_to(CACHE).as_posix()]=p
    if not good:raise ValueError('No sources for '+group)
    return good


def read(p):
    before=p.stat()
    data=p.read_bytes()
    if before.st_size!=len(data) or before.st_mtime_ns!=p.stat().st_mtime_ns:raise ValueError('Changing input '+p.name)
    if p.suffix not in {'.bin','.npy','.npz'}:
        raw=gzip.decompress(data) if data.startswith(b'\x1f\x8b') else data
        if m['SENSITIVE'].search(raw):raise ValueError('Check sensitive content in '+p.name)
    return data


def add(tar,key,data):
    obj=tarfile.TarInfo(key)
    obj.mode=0o600
    obj.size=len(data)
    tar.addfile(obj,io.BytesIO(data))


def local(name,info):
    source=ARCHIVE/name
    oid=info['sha256']
    if source.stat().st_size<256:
        expected=f"version https://git-lfs.github.com/spec/v1\noid sha256:{oid}\nsize {info['bytes']}\n".encode()
        if source.read_bytes()!=expected:raise ValueError('LFS pointer changed')
        source=ROOT/git('rev-parse','--git-common-dir').decode().strip()/'lfs/objects'/oid[:2]/oid[2:4]/oid
    if m['digest'](source)!=oid:raise ValueError('Invalid archive '+name)
    return source


def create(dest):
    dest.mkdir(parents=True,exist_ok=False)
    previous=json.loads((ARCHIVE/MANIFEST).read_bytes())
    infos={}
    for group in GROUPS:
        name='AlgaDoc-'+group+'.tar.gz'
        source=local(name,previous[name])
        files=current(group)
        out=dest/name
        seen=set()
        changes=kept=0
        with out.open('xb') as raw,gzip.GzipFile(filename='',mode='wb',fileobj=raw,compresslevel=3,mtime=0) as gz,tarfile.open(fileobj=gz,mode='w|') as tar:
            with tarfile.open(source,'r|gz') as old:
                for entry in old:
                    key=entry.name
                    if not entry.isfile() or key in seen or not key.startswith(('research/','parallel/')) or '..' in Path(key).parts:
                        raise ValueError('Unexpected entry')
                    seen.add(key)
                    original=old.extractfile(entry).read()
                    if key in files:
                        data=read(files.pop(key))
                        changes+=int(original!=data)
                    else:
                        data=original
                        kept+=1
                    add(tar,key,data)
            if len(seen)!=previous[name]['files']:raise ValueError('Archive count')
            for key,path in sorted(files.items()):add(tar,key,read(path))
        infos[name]=dict(sha256=m['digest'](out),bytes=out.stat().st_size,files=len(seen)+len(files))
        print(group,'added',len(files),'updated',changes,'preserved offline',kept,'bytes',out.stat().st_size,flush=True)
    (dest/MANIFEST).write_text(json.dumps(infos,indent=2,sort_keys=True)+'\n')
    (dest/'AlgaDoc-base.sha256').write_text(m['digest'](ARCHIVE/MANIFEST)+'\n')
    m['verify'](dest,None)


def install(dest):
    if (dest/'AlgaDoc-base.sha256').read_text().strip()!=m['digest'](ARCHIVE/MANIFEST):
        raise ValueError('Archive manifest changed since staging')
    merged=json.loads((ARCHIVE/MANIFEST).read_bytes())
    updated=json.loads((dest/MANIFEST).read_bytes())
    if set(updated)!={'AlgaDoc-'+g+'.tar.gz' for g in GROUPS}:raise ValueError('Unexpected groups')
    expected=[str((ARCHIVE/k).relative_to(ROOT))for k in [MANIFEST,*updated]]
    if git('status','--porcelain','--',*expected).strip():raise ValueError('Existing archive edits')
    m['verify'](dest,None)
    for name in updated:
        local(name,merged[name])
        if updated[name]['files']<merged[name]['files']:raise ValueError('Lost inputs')
    merged.update(updated)
    with tempfile.TemporaryDirectory(dir=ARCHIVE.parent,prefix='AlgaDoc-validated-') as temp:
        tmp=Path(temp)
        for name in updated:
            shutil.copyfile(dest/name,tmp/name)
            if m['digest'](tmp/name)!=updated[name]['sha256']:raise ValueError('Staging drift')
        (tmp/MANIFEST).write_text(json.dumps(merged,indent=2,sort_keys=True)+'\n')
        for name in [*updated,MANIFEST]:os.replace(tmp/name,ARCHIVE/name)
    m['verify'](ARCHIVE,None)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    parser.add_argument('--install',action='store_true')
    args=parser.parse_args()
    if args.install:install(args.directory)
    else:create(args.directory)
