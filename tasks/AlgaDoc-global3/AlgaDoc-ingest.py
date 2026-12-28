"""Reduce pinned GLCD Part 3 shards without publishing partial or unverified aggregates."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import sys
import tarfile
import tempfile
import h5py
import numpy as np
import zstandard
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from modules.outlook.modis import reduce_nc,CACHE,day,iso

ROOT=CACHE.parent/'parallel/AlgaDoc-global3'
READY=ROOT/'ready'
MANIFEST=READY/'AlgaDoc-manifest.json'
DOI='10.5281/zenodo.22913019'
SCHEMA='AlgaDoc-GLCD3/1'


def digest(p,algorithm='sha256'):
    with p.open('rb')as f:return hashlib.file_digest(f,algorithm).hexdigest()


def summarize(a,n):
    if a.ndim!=2 or a.shape[1]!=4 or a.dtype!=np.dtype('f4') or not np.isfinite(a).all():raise ValueError('bad array')
    t,x,s,k=a.T
    if (np.any(np.diff(t)<=0) or np.any(t<day('2000-02-24')) or np.any(t>day('2024-12-31'))
            or np.any(t%1) or np.any(x<0) or np.any(s<0) or np.any(k%1)
            or np.any(k<3) or np.any(k>n)):raise ValueError('bad values')
    ref=k[t<day('2017-01-01')]
    if not len(ref):return 'missing_reference'
    limit=max(3,math.ceil(np.percentile(ref,95)/10))
    d=t[k>=limit]
    if len(d)<60:return 'short_series'
    recent=int(np.sum(d>=day('2023-01-01')))
    if not recent:return 'no_recent_days'
    return dict(days=len(t),recent=recent,last=iso(d[-1]),pixels=n,filtered=len(d),reference=int(np.sum(d<day('2017-01-01'))))


def verify(m):
    if m['doi']!=DOI or m['schema']!=SCHEMA:raise ValueError('manifest schema')
    for i,r in m['files'].items():
        if not i.isdecimal() or str(int(i))!=i or r['archive'] not in m['archives']:raise ValueError('manifest record')
        p=READY/(i+'.npz')
        if digest(p)!=r['sha256']:raise ValueError(i)
        with np.load(p,allow_pickle=False)as z:
            result=summarize(z['days'],int(z['n']))
        if not isinstance(result,dict) or any(r[k]!=v for k,v in result.items()):raise ValueError(i)


def publish(key):
    data=json.loads((HERE/'AlgaDoc-index.json').read_text())
    if not re.fullmatch(r'\d{7}-\d{7}\.tar\.zst',key) or data['doi']!=DOI:raise ValueError('archive key')
    ids=set(data['matches'][key])
    index=json.loads((ROOT/'AlgaDoc-zen3.json').read_text())
    if index['doi']!=DOI:raise ValueError('wrong record')
    item,=[f for f in index['files'] if f['key']==key]
    p=ROOT/key
    if p.stat().st_size!=item['size'] or 'md5:'+digest(p,'md5')!=item['checksum']:raise ValueError('checksum mismatch')
    READY.mkdir(parents=True,exist_ok=True)
    m=json.loads(MANIFEST.read_text())if MANIFEST.exists() else dict(doi=DOI,schema=SCHEMA,archives={},files={})
    verify(m)
    if key in m['archives']:return
    seen=set()
    counts=Counter()
    with p.open('rb')as src,zstandard.ZstdDecompressor().stream_reader(src)as reader,tarfile.open(fileobj=reader,mode='r|')as tar:
        for entry in tar:
            if entry.isdir():continue
            match=re.fullmatch(re.escape(key[:-8])+r'/GLCD250-MOD_(\d{7})\.nc',entry.name)
            if not match or not entry.isfile():raise ValueError('unexpected archive member')
            i=int(match[1])
            if i not in ids:continue
            if i in seen or str(i) in m['files']:raise ValueError('duplicate ID')
            if entry.size>1_500_000_000 or shutil.disk_usage(ROOT).free<5_000_000_000:raise IOError('space limit')
            seen.add(i)
            with tempfile.TemporaryFile(dir=ROOT)as f:
                shutil.copyfileobj(tar.extractfile(entry),f)
                if f.tell()!=entry.size:raise IOError('member length')
                f.seek(0)
                with h5py.File(f,'r')as h:
                    if h['time'].attrs.get('units')!=b'days since 2000-02-24' or h['chlor_a'].attrs.get('units')!=b'mg m-3':raise ValueError('units')
                f.seek(0)
                a,n=reduce_nc(f)
            a=a.astype('f4')
            summary=summarize(a,n)
            if isinstance(summary,str):
                counts[summary]+=1
                continue
            target=READY/f'{i}.npz'
            tmp=target.with_suffix('.tmp')
            with tmp.open('wb')as f:np.savez_compressed(f,days=a,n=n)
            tmp.replace(target)
            m['files'][str(i)]=dict(archive=key,sha256=digest(target),**summary)
            counts['retained']+=1
            if counts['retained']%50==0:print(key,len(seen),dict(counts))
    if seen!=ids:raise ValueError(f'missing IDs {len(ids-seen)}')
    m['archives'][key]=dict(md5=item['checksum'].split(':')[1],bytes=item['size'],matched=len(ids),counts=dict(counts))
    verify(m)
    tmp=MANIFEST.with_suffix('.tmp')
    tmp.write_text(json.dumps(m,sort_keys=True,indent=1)+'\n')
    tmp.replace(MANIFEST)
    print('published',key,counts,'total',len(m['files']),'recent',sum(r['recent']for r in m['files'].values()))


if __name__=='__main__':
    if not __debug__:raise RuntimeError('Do not disable validation')
    p=argparse.ArgumentParser()
    p.add_argument('keys',nargs='*')
    p.add_argument('--verify',action='store_true')
    a=p.parse_args()
    for key in a.keys:publish(key)
    if a.verify:verify(json.loads(MANIFEST.read_text()))
