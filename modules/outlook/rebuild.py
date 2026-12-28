"""Rebuild the AlgaDoc publication from locally collected sources. Run from the project root."""
from pathlib import Path
import subprocess,sys,datetime as dt,time,os
from .archive import CACHE
from .spatial import utc

STEPS=['optical_series','monitoring','field_import','sample_sites','hydrology','power --package','part3','modstudy','glcd_history','fresh','aqua_trial','aqua_season','age_audit','transfer','train_relative','meteorology','train_water_weather','season_check',
       'train_trends','train_align','train --weather','validation','stations','insitu','regional',
       'gems','localities','victoria','taxa','point','ledger','batch --live','chlorophyll_archive','tests/test_outlook.py']

def run():
    started=utc()
    log=CACHE/'builds'/dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    log.mkdir(parents=True,exist_ok=False)
    print(log,flush=True)
    for step in STEPS:
        if started!=utc():raise RuntimeError('UTC date changed during publication. Rebuild after midnight.')
        name,*args=step.split()
        cmd=[sys.executable,'-Bu']+([name] if name.endswith('.py') else ['-m','modules.outlook.'+name])+args
        path=log/(Path(name).name+'.log')
        print(str(dt.datetime.now())[:19],step,flush=True)
        with path.open('w')as out:
            result=subprocess.run(cmd,stdout=out,stderr=subprocess.STDOUT)
        if result.returncode:
            print(path.read_text()[-1300:])
            result.check_returncode()
    print('Tested',started,flush=True)
if __name__=='__main__':run()
