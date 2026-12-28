"""Build the public AlgaDoc evidence summary from verified, pinned tests."""
import hashlib,json,subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent
BASE=HERE.parents[1]
ASSETS=BASE/'design/globe/assets'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(name):return json.loads((HERE/('AlgaDoc-'+name+'.json')).read_bytes())
def asset(name):return HERE/('AlgaDoc-'+name)


def comparison(version,leads):
    path=version+':modules/outlook/data/AlgaDoc-'
    raw=subprocess.check_output(['git','show',path+'lag-test.json'],cwd=BASE)
    doc=json.loads(raw)
    models=json.loads(subprocess.check_output(['git','show',path+'transfer.json'],cwd=BASE))
    assert doc['cci_gap']==1458
    for lead in leads:
        rec=doc[str(lead)]['locked_transfer']
        model=models[str(lead)]['olci']
        assert rec['passed'] and model['enabled'] and model['archive_gap_passed'] and model['short_gap_passed']
        assert model['weights']==rec['weights'] and model['intercept']==rec['intercept']
        item=rec['geographic']
        assert item['first'][:4]==item['last'][:4]=='2022'
        assert item['vs_season'][0]>0 and item['vs_control'][0]>0
        yield dict(version=version[:7],commit=version,target='Lakes_cci',year=2022,lead=lead,delay=doc['cci_gap'],
            source_hash=hashlib.sha256(raw).hexdigest(),skill_fraction=1-item['brier']/item['season_brier'],
            **{key:item[key] for key in ('n','lakes','brier','season_brier','blocks','vs_season','inputs','lake_ci95','control_brier')})


def publish():
    ext=read('external')
    verify=read('external-check')
    intake=read('replication')
    glcd=read('GLCD-OLCI')
    assert verify['results_sha256']==sha(asset('external.json'))
    assert verify['check_sha256']==sha(asset('external-check.py'))
    assert verify['replay_sha256']==sha(asset('check.py'))
    assert len(verify['cases'])==12 and len(ext['runs'])==6
    assert ext['models_sha256']==sha(asset('replay.json'))==sha(ASSETS/'AlgaDoc-alerts.json')
    assert ext['code_sha256']==sha(asset('external.py')) and ext['protocol_sha256']==sha(asset('external.md'))
    for c in verify['cases']:
        run,=[r for r in ext['runs'] if r['lead_days']==c['horizon'] and r['assumed_latency_days']==c['delay']]
        g=run[c['group']]
        assert (c['issued'],c['lakes'],c['known'])==(g['issue_days'],g['calendar_lakes'],g['scored'])
    assert intake['code_sha256']==sha(asset('replication.py'))
    assert intake['evaluator_sha256']==sha(asset('intake.py'))
    assert intake['input_sha256']==sha(asset('replication.csv.gz'))
    assert intake['protocol_sha256']==sha(asset('replication.md'))
    assert intake['meta_sha256']==sha(asset('replication-input.json'))
    assert glcd['script_sha256']==sha(asset('GLCD-OLCI.py'))
    assert glcd['protocol_sha256']==sha(asset('GLCD-OLCI.md'))
    assert glcd['scenes_sha256']==sha(asset('GLCD-OLCI-scenes.json.gz'))
    channels=[]
    for k,r in intake['sites'].items():
        item={name:v for name,v in r.items() if name not in ('events','lag_1','lag_6')}
        for lag in ('lag_1','lag_6'):
            if lag in r:
                item[lag]={field:r[lag][field] for field in ('daily','four')}
                for s in item[lag].values():
                    assert s['pairs']+s['returned_below']+s['unknown']==r['confirmed']
        channels.append(dict(series=k,**item))
    assert sum(c['observed_hours']for c in channels)==read('replication-input')['valid']
    cci=[next(comparison(version,[14])) for version in ('6de2c24','7452cd2')]
    reference=list(comparison('457f0c84339e690c39479df62e4645861ffc8d9f',[14,30]))
    assert all(r['n']==reference[0]['n'] and r['season_brier']==reference[0]['season_brier'] for r in cci)
    result=dict(schema='AlgaDoc-checks/1',cci=cci,reference=reference,glcd_olci=glcd,extra_channels=channels,
         external={k:v for k,v in ext.items() if k!='eligible_ids'},recalculation=verify,
         attribution=['S. Yang et al., GLCD250-MOD. Derived lake series and historical comparisons.',
                      'https://doi.org/10.5281/zenodo.22912781','https://doi.org/10.5281/zenodo.22913019',
                      'https://creativecommons.org/licenses/by/4.0/','Contains modified Copernicus Sentinel-3 data.',
                      'USGS 32315, in situ chlorophyll relative fluorescence. Each station links to the original source.'])
    (ASSETS/'AlgaDoc-checks.json').write_text(json.dumps(result,allow_nan=False,separators=(',',':'))+'\n')
    print('replayed',sum(c['issued']for c in verify['cases']),'lake dates across settings,',len(channels),'additional USGS channels')


if __name__=='__main__':publish()
