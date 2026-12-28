"""One serialized, capped source cache for public analytical records only."""
from pathlib import Path
import requests,sys,os,fcntl,json,hashlib,datetime as dt,time,re
C=Path.home()/'.cache/algadoc/parallel/AlgaDoc-chemistry'
C.mkdir(exist_ok=True,parents=True)
def get(key,url,cap=12_000_000):
    if not re.fullmatch('[A-Za-z0-9.=_-]+',key) or not url.startswith('https://'): raise ValueError(key)
    display=re.sub(r"(?i)(api_key=)[^&]+",r"\1[official-download-link]",url)
    dest=C/('AlgaDoc-'+key)
    with (C/'AlgaDoc-network.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        ledger=C/'AlgaDoc-transfer.jsonl'
        history=[json.loads(x) for x in ledger.read_text().splitlines()] if ledger.exists() else []
        if dest.exists():
            rec=next(r for r in reversed(history) if r['key']==key and r.get('sha256'))
            if rec['url']!=display or rec['sha256']!=hashlib.sha256(dest.read_bytes()).hexdigest(): raise ValueError(key)
            return dest
        amount=sum(x['size'] for x in history)
        cap=min(cap,35_000_000-amount)
        if cap<=0: raise ValueError('budget')
        rec=dict(key=key,url=display,size=0)
        tmp=dest.with_name(dest.name+'.part')
        try:
            time.sleep(.45)
            with requests.get(url,timeout=(8,40),stream=True,headers={'User-Agent':'AlgaDoc/1.0 (water quality research)'}) as r:
                rec.update(status=r.status_code,modified=r.headers.get('Last-Modified',''),ctype=r.headers.get('Content-Type',''))
                if r.status_code==400:
                    fragment=next(r.iter_content(850),b'')
                    rec['size']=len(fragment)
                    print(fragment.decode(errors='replace')[:320],flush=True)
                r.raise_for_status()
                if int(r.headers.get('Content-Length',0))>cap: raise ValueError('cap')
                h=hashlib.sha256()
                with tmp.open('wb') as f:
                    for b in r.iter_content(32768):
                        rec['size']+=len(b)
                        if rec['size']>cap:raise ValueError('cap')
                        h.update(b);f.write(b)
                tmp.replace(dest)
                rec['sha256']=h.hexdigest()
        finally:
            tmp.unlink(missing_ok=True)
            rec['fetched_utc']=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
            with ledger.open('a') as f:f.write(json.dumps(rec)+'\n')
        return dest

def raw(k):return C/('AlgaDoc-'+k)
def records():
    p=raw('transfer.jsonl')
    return [json.loads(x)for x in p.read_text().splitlines()] if p.exists()else[]
