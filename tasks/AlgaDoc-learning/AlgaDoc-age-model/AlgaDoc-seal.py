"""Freeze the candidate and evaluation rules before any predictions."""
from pathlib import Path
import runpy
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-data.py'))).items() if not k.startswith('__')})
if __name__=='__main__':
    if not file('seal.json').exists():
        assert not file('predictions.npz').exists() and not file('metrics.csv').exists()
        write('seal',dict(created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),commitments=commitments()))
    locked()
    print('AlgaDoc sealed protocol and code',sha(file('seal.json')))
