"""Rebuild the AlgaDoc publication from locally collected sources. Run from the project root."""
from pathlib import Path
import subprocess,sys,datetime as dt,time,os
from .archive import CACHE
from .spatial import utc

STEPS=['optical_series','monitoring','occurrences','field_import','water_context','sample_sites','hydrology','power --package','part3','modstudy','glcd_history','fresh','alpine','dynamics','oc3_alerts','aqua_trial','aqua_season','age_audit','transfer','train_relative','meteorology','train_water_weather','season_check',
       'train_trends','train_align','train --weather','validation','stations','insitu','regional',
       'gems','localities','victoria','taxa','point','ledger','train_enso','train_level --refresh-inputs','batch --live','chlorophyll_archive','results','tests/test_outlook.py']

def run():
    started=utc()
    log=CACHE/'builds'/dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    log.mkdir(parents=True,exist_ok=False)
    print(log,flush=True)
    # All downstream comparisons and forecasts share the same acquisition cutoff.
    env=dict(os.environ,ALGADOC_ARCHIVE_CUTOFF_NS=str(time.time_ns()-2_000_000_000))
    for step in STEPS:
        if started!=utc():raise RuntimeError('UTC date changed during publication. Rebuild after midnight.')
        name,*args=step.split()
        cmd=[sys.executable,'-Bu']+([name] if name.endswith('.py') else ['-m','modules.outlook.'+name])+args
        path=log/(Path(name).name+'.log')
        print(str(dt.datetime.now())[:19],step,flush=True)
        with path.open('w')as out:
            result=subprocess.run(cmd,stdout=out,stderr=subprocess.STDOUT,env=env)
        if result.returncode:
            print(path.read_text()[-1300:])
            result.check_returncode()
    print('Tested',started,flush=True)
if __name__=='__main__':run()
