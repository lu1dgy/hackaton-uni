"""Memory and storage bounded processing of optional GLCD250-MOD shards."""
import tempfile,json,hashlib,time,shutil,requests,subprocess
from .modis import CACHE,RECORD,ingest
from pathlib import Path
def expand():
    files=requests.get(RECORD,timeout=45).json()['files']
    # Smaller archives first. A completed archive is kept as daily aggregates.
    for first in [201,301,1001,401,501,1101,601,1301,1201,701,1501,1601,801,901]:
        if (CACHE/'pause-modis').exists():break
        key=f'{first:07}-{first+99:07}.tar.zst'
        item=next(f for f in files if f['key']==key)
        if shutil.disk_usage(CACHE).free < item['size'] + 6_000_000_000:break
        stamp=CACHE/f'processed-{first}.json'
        if stamp.exists():continue
        try:
            if item['size']>0:
                base=CACHE/'transfer-parts'
                base.mkdir(exist_ok=True)
                dest=base/key
                print('download',first,time.time())
                # Restart curl outside its own retry loop: internal retries can truncate the partial file.
                for trial in range(12):
                    if dest.exists() and dest.stat().st_size==item['size']:break
                    if (CACHE/'pause-modis').exists():return
                    r=subprocess.run(['curl','--connect-timeout','30','--max-time','14400','--speed-limit','1000','--speed-time','155','-fsSL','-C','-','-o',str(dest),item['links']['self']])
                    if not r.returncode:break
                    print('resume',first,trial,dest.stat().st_size if dest.exists() else 0)
                    time.sleep(min(180,8*(trial+1)))
                with dest.open('rb') as f:
                    if 'md5:'+hashlib.file_digest(f,'md5').hexdigest()!=item['checksum']:raise ValueError('checksum')
                print('verified',first,time.time())
                ingest(dest)
                stamp.write_text(json.dumps([item['key'],item['checksum'],item['size']]))
                # Release only our own verified, successfully processed temporary transfer.
                dest.unlink()
        except Exception as e:
            print('failed',first,type(e).__name__)
            time.sleep(30)
if __name__=='__main__':expand()
