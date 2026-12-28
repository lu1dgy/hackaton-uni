"""AlgaDoc. Apply locked daily warnings to additional GLCD lakes without refitting."""
from pathlib import Path
import hashlib, importlib, io, json, subprocess, sys, zipfile
import numpy as np
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
r=importlib.import_module('AlgaDoc-replay')
BASE=r.REV
NEW='7452cd2b12e469f27488fba0aba659695e17cff1'
outpath=HERE/'AlgaDoc-external.json'
sha=lambda buf:hashlib.sha256(buf).hexdigest()


def fixed():
    raw=subprocess.check_output(['git','show',NEW+':tasks/AlgaDoc-alerts/AlgaDoc-replay.json'],cwd=r.ROOT)
    assert raw==(HERE/'AlgaDoc-replay.json').read_bytes()
    fit=json.loads(raw)
    assert fit['script_sha256']==sha((HERE/'AlgaDoc-replay.py').read_bytes())
    prior=r.data()
    assert fit['source_sha256']==r.DIGESTS and fit['base_lakes']==len(prior)
    with zipfile.ZipFile(io.BytesIO(r.fetch('GLCD.zip'))) as z:
        old=set(map(int,z.namelist()))
    r.REV=NEW
    inputs=r.data()
    with zipfile.ZipFile(io.BytesIO(r.fetch('GLCD.zip'))) as z:
        current=set(map(int,z.namelist()))
    assert old<=current
    fresh={k:v for k,v in inputs.items() if k not in old}
    assert set(fresh).isdisjoint(old) and set(fresh)<=current
    return prior,fresh,fit,dict(base_revision=BASE,data_revision=NEW,
        data_sha256=r.DIGESTS.copy(),models_sha256=sha(raw),original_ids=len(old),
        extra_ids=len(current-old),eligible_new_lakes=len(fresh),eligible_ids=sorted(fresh),
        code_sha256=sha(Path(__file__).read_bytes()),protocol_sha256=sha((HERE/'AlgaDoc-external.md').read_bytes()))


def run():
    prior,fresh,fit,out=fixed()
    out.update(issued=fit['issued'],resolution='calendar_day',live=False,outcome=fit['outcome'],runs=[])
    for original in fit['runs']:
        h=original['lead_days']
        lag=original['assumed_latency_days']
        # Establish the geographic cells actually used in development, excluding withheld tiles.
        dev=r.arrays(prior,h,lag)
        cells=set(dev[(dev[:,2]<2)&(dev[:,6]==0),1].astype(int))
        assert sum(dev[:,2]==0)==original['train_labels']
        assert sum((dev[:,2]==1)&(dev[:,6]==0))==original['models']['trend']['dev_days']
        del dev
        # Request only the 2023–24 rows from the unchanged evaluator.
        new={i:(x,p80,block,True) for i,(x,p80,block,flag) in fresh.items()}
        z=r.arrays(new,h,lag)
        assert np.all(z[:,2]==3) and np.all(z[:,3]>=r.TEST) and np.all(z[:,5]<=z[:,3]-lag)
        assert set(z[:,0].astype(int))==set(fresh)
        group=np.isin(z[:,1],list(cells))
        result=dict(lead_days=h,assumed_latency_days=lag,development_cells=len(cells))
        for key,mask in [('unseen_cells',~group),('known_cells',group)]:
            q=z[mask]
            a=r.assess(q,original['models'])
            a['total_cells']=len(np.unique(q[:,1]))
            a['positive_vs_season']=bool(a['season_minus_trend']['ci95'][0]>0)
            result[key]=a
            b=a['methods']['trend']
            print(lag,h,key,a['calendar_lakes'],a['observed_onsets'],b['detected'],b['false_alerts'],
                  b['unverified'],round(b['brier'],6),a['season_minus_trend']['ci95'],flush=True)
            del q
        assert sum(result[k]['calendar_lakes'] for k in ('unseen_cells','known_cells'))==len(fresh)
        out['runs'].append(result)
        del z
    outpath.write_text(json.dumps(out,indent=1,sort_keys=True,allow_nan=False)+'\n')


if __name__=='__main__':run()
