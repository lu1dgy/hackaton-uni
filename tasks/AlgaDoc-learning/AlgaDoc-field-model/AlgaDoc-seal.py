from pathlib import Path
import runpy
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-core.py'))).items()if not k.startswith('__')})
if __name__=='__main__':
    if not file('seal.json').exists():
        assert not file('fit.json').exists() and not file('forecasts.npz').exists()
        write('seal',dict(created=dt.datetime.now(dt.timezone.utc).isoformat(),commitments=commitments()))
    locked()
    print('Sealed',sha(file('seal.json')))
