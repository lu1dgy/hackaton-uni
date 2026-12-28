"""Serialize, cache and count network bytes including failed GETs. Never send credentials."""
import gzip,hashlib,json,os,fcntl,time
from pathlib import Path
import requests
HERE=Path(__file__).resolve().parent
ROOT=Path.home()/'.cache/algadoc/parallel/AlgaDoc-optical/AlgaDoc-hourly'
ROOT.mkdir(exist_ok=True,parents=True)
LEDGER=ROOT/'AlgaDoc-downloads.json'
CAP=475000000
def digest(b):return hashlib.sha256(b).hexdigest()
def atomic(file,b):
    t=ROOT/f'AlgaDoc-temp-{os.getpid()}'
    t.write_bytes(b); t.replace(file)
def save(file,obj):atomic(file,json.dumps(obj,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode())
def read(path):return json.loads(path.read_bytes())
session=requests.Session()
session.headers.update({'User-Agent':'AlgaDoc/LakeScience 2026','Accept-Encoding':'gzip, deflate'})
def get(name,url,limit=3000000,offline=False):
    assert Path(name).name==name and url.startswith('https://')
    p=ROOT/('AlgaDoc-'+name)
    with (ROOT/'AlgaDoc-hourly.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        ledger=read(LEDGER) if LEDGER.exists() else dict(received=0,charged=0,calls=0,files={})
        if p.exists():
            data=gzip.decompress(p.read_bytes()) if p.suffix==".gz" else p.read_bytes()
            info=ledger['files'][name]
            if info['url']!=url or digest(data)!=info['sha256']:raise ValueError('pinned URL or checksum mismatch '+name)
            return data
        if offline:raise FileNotFoundError(p)
        if ledger['charged']+limit>CAP:raise RuntimeError('transfer_limit')
        ledger['charged']+=limit
        ledger['calls']+=1
        save(LEDGER,ledger)
        try:
            with session.get(url,stream=True,timeout=(8,35)) as req:
                raw=req.raw.read(limit+1,decode_content=False)
                if len(raw)>limit:raise ValueError('limit '+str(len(raw)))
                ledger['charged']+=len(raw)-limit+1024
                ledger['received']+=len(raw)
                save(LEDGER,ledger)
                if req.status_code!=200:raise ValueError(f'HTTP {req.status_code} {raw[:120]}')
                if req.headers.get('Content-Encoding','')=='gzip':
                    data=gzip.decompress(raw)
                elif req.headers.get('Content-Encoding','')=='deflate':
                    import zlib
                    data=zlib.decompress(raw)
                else:data=raw
                ledger['files'][name]=dict(url=url,sha256=digest(data),raw_bytes=len(raw),size=len(data))
                save(LEDGER,ledger)
                atomic(p,gzip.compress(data,compresslevel=3,mtime=0) if p.suffix==".gz" else data)
                return data
        finally:time.sleep(.3)
