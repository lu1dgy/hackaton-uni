"""Fetch selected GLCD250-MOD Part 3 shards into separate, resumable staging."""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import shutil
import time
import requests

BASE='https://zenodo.org/api/records/22913019'
STAGE=Path.home()/'.cache/algadoc/parallel/AlgaDoc-global3'
STOP=STAGE.parent.parent/'research/pause-modis'


def digest(path):
    with path.open('rb') as stream:
        return 'md5:'+hashlib.file_digest(stream,'md5').hexdigest()


def fetch(item,end):
    key=item['key']
    url=BASE+'/files/'+key+'/content'
    if item['links']['self']!=url or not key.endswith('.tar.zst') or '/' in key:raise ValueError(key)
    total=item['size']
    final=STAGE/key
    part=STAGE/(key+'.part')
    def paused():
        return time.time()>=end or STOP.exists() or (STAGE/'pause').exists() or shutil.disk_usage(STAGE).free<7_500_000_000
    if final.exists():
        if final.stat().st_size!=total or digest(final)!=item['checksum']:raise ValueError(key)
        return
    for attempt in range(10):
        pos=part.stat().st_size if part.exists() else 0
        if paused():return False
        if pos==total:break
        if pos>total:raise ValueError('Excess bytes')
        try:
            print(key,'start',pos,total,dt.datetime.now().isoformat())
            with requests.get(url,headers={'Range':f'bytes={pos}-','Accept-Encoding':'identity'},timeout=(20,70),stream=True) as r:
                if r.status_code==429:
                    time.sleep(max(120,int(r.headers.get('Retry-After',180))))
                    continue
                r.raise_for_status()
                if r.status_code==206:
                    if r.headers.get('Content-Range')!=f'bytes {pos}-{total-1}/{total}':raise IOError('range')
                elif pos or r.status_code!=200:raise IOError('resume unavailable')
                with part.open('ab') as out:
                    for chunk in r.iter_content(256*1024):
                        if paused():return False
                        if out.tell()+len(chunk)>total:raise ValueError('Excess bytes')
                        out.write(chunk)
                        if out.tell()%(32*1024**2)==0:print(key,out.tell(),dt.datetime.now().isoformat())
            if part.stat().st_size==total:break
        except (requests.RequestException,IOError) as exc:
            print(key,type(exc).__name__,str(exc)[:90])
            time.sleep(min(100,15*(attempt+1)))
    if not part.exists() or part.stat().st_size!=total:raise IOError('partial transfer')
    if digest(part)!=item['checksum']:raise ValueError('Zenodo checksum mismatch')
    part.replace(final)
    print(key,'verified',item['checksum'],dt.datetime.now().isoformat())
    return True


def main():
    arg=argparse.ArgumentParser()
    arg.add_argument('first',type=int,nargs='+')
    arg.add_argument('--until',required=True,type=dt.datetime.fromisoformat,help='ISO 8601 with offset')
    a=arg.parse_args()
    if a.until.tzinfo is None:raise ValueError('UTC offset required')
    STAGE.mkdir(parents=True,exist_ok=True)
    metadata=STAGE/'AlgaDoc-zen3.json'
    if not metadata.exists():
        r=requests.get(BASE,timeout=35)
        r.raise_for_status()
        metadata.write_bytes(r.content)
    index=json.loads(metadata.read_bytes())
    if str(index['id'])!='22913019':raise ValueError('wrong record')
    files={int(item['key'].split('-')[0]):item for item in index['files'] if item['key'].endswith('.tar.zst')}
    for start in a.first:
        if fetch(files[start],a.until.timestamp()) is False:break

if __name__=='__main__':main()
