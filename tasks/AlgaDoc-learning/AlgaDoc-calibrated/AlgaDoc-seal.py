from pathlib import Path
import runpy
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-data.py'))).items()if not k.startswith('__')})
if __name__=='__main__':
    if not file('seal.json').exists():
        assert not any(file(k).exists()for k in ('fit.json','weights.json','forecasts.npz','metrics.csv'))
        write('seal',dict(created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),commitments=commitments()))
    locked();print('AlgaDoc protocol',sha(file('seal.json')))
