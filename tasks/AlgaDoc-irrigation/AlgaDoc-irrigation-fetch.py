"""Serial download of the 93 operator-published PDFs indexed in the checked extract."""
import argparse
from pathlib import Path
import json
import subprocess
import time
from urllib.parse import urlparse

HERE=Path(__file__).resolve().parent
CACHE=Path.home()/'.cache/algadoc/parallel/AlgaDoc-irrigation'
EVIDENCE=HERE/'AlgaDoc-irrigation-evidence.json'
CAP=550_000_000
FILE_MAX=5_000_000

def local(record):
    return CACHE/('AlgaDoc-'+record['panel']+'-'+record['code']+'.pdf')

def download(record,refresh):
    url=record['source_url']
    u=urlparse(url)
    if not (u.scheme=='https' and u.netloc=='maagreyasher.co.il' and
            u.path.startswith('/wp-content/uploads/') and u.path.endswith('.pdf') and not u.query):
        raise ValueError('unexpected source URL')
    dest=local(record)
    if dest.is_file() and not refresh:
        return True
    if sum(f.stat().st_size for f in CACHE.rglob('*') if f.is_file())+FILE_MAX>CAP:
        raise ValueError('cache size cap reached')
    partial=dest.with_suffix('.part')
    try:
        job=subprocess.run(['curl','--fail','--silent','--show-error','--max-time','25',
            '--max-filesize',str(FILE_MAX),'--output',str(partial),'--write-out','%{http_code}',url],
            text=True,capture_output=True)
        if job.stdout in ('403','429'):raise SystemExit('Stopped on refusal or rate limit')
        if job.returncode or job.stdout!='200':
            print('unavailable',dest.name,job.stdout,flush=True)
            return False
        data=partial.read_bytes()
        if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-1024:]:
            print('unexpected format',dest.name,flush=True)
            return False
        partial.replace(dest)
        return True
    finally:
        partial.unlink(missing_ok=True)
        time.sleep(.75)

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--refresh',action='store_true')
    opt=cli.parse_args()
    CACHE.mkdir(parents=True,exist_ok=True)
    records=json.loads(EVIDENCE.read_bytes())['analyses']
    records.sort(key=lambda r:(r['site']!='afek',r['site']!='damon',r['site']!='adamit-aramshe',r['site'],r['date']))
    n=0
    for j,entry in enumerate(records):
        n+=int(download(entry,opt.refresh))
        if (j+1)%20==0:print('Processed',j+1,'available',n,flush=True)
    print('Available',n,'of',len(records))
