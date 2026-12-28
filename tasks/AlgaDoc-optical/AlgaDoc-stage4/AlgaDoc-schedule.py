"""AlgaDoc single local 05:51 Israel release. Load no project code until execution."""
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from zoneinfo import ZoneInfo
UTC=dt.timezone.utc
HERE=Path(__file__).resolve().parent
W=Path.home()/'.cache/algadoc/parallel/AlgaDoc-optical/AlgaDoc-stage4'
MARK=W/'AlgaDoc-final.json'
TARGET=dt.datetime(2026,12,28,5,51,tzinfo=ZoneInfo('Asia/Jerusalem'))
FINAL=HERE/'AlgaDoc-final'
now=lambda:dt.datetime.now(UTC)

def status(state,**extra):
    part=W/f'AlgaDoc-final-{os.getpid()}.part'
    part.write_text(json.dumps(dict(state=state,scheduled=TARGET.isoformat(),updated_utc=now().isoformat(),
                           pid=os.getpid(),**extra),ensure_ascii=False))
    part.replace(MARK)

def launch(argument):
    env=dict(os.environ,TMPDIR=str(W),PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=str(Path.home()/'.cache/algadoc/research/deps'),
             OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',VECLIB_MAXIMUM_THREADS='1')
    cmd=[sys.executable,'-Bu',str(HERE/'AlgaDoc-global.py'),*argument]
    return subprocess.run(cmd,cwd=HERE,env=env,stdin=subprocess.DEVNULL).returncode

def main():
    with (W/'AlgaDoc-scheduled.lock').open('a')as lock:
        fcntl.flock(lock,fcntl.LOCK_NB|fcntl.LOCK_EX)
        if FINAL.exists():raise FileExistsError(FINAL)
        remaining=(TARGET-now()).total_seconds()
        if remaining>0:
            status('scheduled')
            time.sleep(remaining)
        status('building')
        # Each run gets a new interpreter. A changed importer cannot leave stale code in the timer.
        rc=launch(['--final'])
        if rc and not FINAL.exists() and now()<TARGET+dt.timedelta(minutes=5):
            status('retry_after_failed_build')
            rc=launch(['--final'])
        if rc:raise RuntimeError('Build failed. See AlgaDoc-scheduled.log')
        status('rechecking',path=str(FINAL))
        if launch(['--verify',FINAL.name]):raise RuntimeError('Recheck failed. See AlgaDoc-scheduled.log')
        meta=json.loads((FINAL/'AlgaDoc-series-audit.json').read_bytes())
        status('verified',path=str(FINAL),stats=meta['stats'],pairs=meta['linked']['pairs'],
               sha256=hashlib.sha256((FINAL/'AlgaDoc-checksums.json').read_bytes()).hexdigest())

if __name__=='__main__':
    try:main()
    except (BlockingIOError,FileExistsError):raise
    except BaseException as e:
        status('failed',error=str(e)[:360])
        raise
