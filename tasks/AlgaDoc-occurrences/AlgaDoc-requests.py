"""Serial public observational-data downloads for AlgaDoc. No accounts or mutable remote operations."""
from pathlib import Path
import hashlib
import datetime as dt
import json
import fcntl
import re
import time
from urllib.parse import urlparse

CACHE = Path.home()/'.cache/algadoc/parallel/AlgaDoc-occurrences'
FI = 'https://rajapinnat.ymparisto.fi/api/kasviplanktonrajapinta/1.1/odata/'
MAX_BYTES = 158_000_000


def get(name, url, cap=3_000_000, pause=.6, fields=None):
    import requests
    CACHE.mkdir(exist_ok=True,parents=True)
    if not re.fullmatch(r'[a-zA-Z0-9_.-]+', name) or urlparse(url).scheme!='https':
        raise ValueError(name)
    path = CACHE/('AlgaDoc-'+name)
    meta = path.with_suffix(path.suffix+'.meta')
    with (CACHE/'AlgaDoc-monitor.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if path.exists() and meta.exists():
            info=json.loads(meta.read_bytes())
            data=path.read_bytes()
            if hashlib.sha256(data).hexdigest()!=info['sha256'] or info['url']!=url:
                raise ValueError(f'{name} changed')
            return data
        size=sum(f.stat().st_size for f in CACHE.iterdir())
        cap=min(cap,MAX_BYTES-size)
        if cap<=0:raise ValueError('budget')
        time.sleep(pause)
        with requests.get(url, stream=True, allow_redirects=False, headers={'User-Agent':'AlgaDoc/1.0 water quality historical monitoring'}, timeout=(10,50)) as r:
            if r.status_code!=200:
                raise ValueError(f'{name} HTTP {r.status_code}')
            data=bytearray()
            for chunk in r.iter_content(32768):
                data.extend(chunk)
                if len(data)>cap:raise ValueError('response cap')
            if fields:
                data=json.dumps(fields(json.loads(data)),ensure_ascii=False,separators=(',',':')).encode()
            if name.endswith('.json'):json.loads(data)
            path.write_bytes(data)
            meta.write_text(json.dumps(dict(url=url,size=len(data),sha256=hashlib.sha256(data).hexdigest(),
                observed_utc=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'))))
            return bytes(data)
