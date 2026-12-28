"""Source-preserving additive import, no time leaks and no duplicate satellite pairs."""
from pathlib import Path
import runpy,datetime as dt,csv,json,hashlib,collections,gzip
R=Path(__file__).resolve().parent
def verify(name):
    root=R/name
    imp=runpy.run_path(str(root/'AlgaDoc-import.py'))
    manifest=json.loads((root/'AlgaDoc-audit.json').read_bytes())
    for k,h in manifest['sha256'].items():
        assert hashlib.sha256((root/('AlgaDoc-'+k)).read_bytes()).hexdigest()==h,k
    rows={x['id']:x for x in imp['samples'](history=True)}
    assert len(rows)==manifest['linked']['rows']
    return rows,manifest,imp
def tests():
    old,prior,_=verify('AlgaDoc-global')
    current,report,imp=verify('AlgaDoc-v3')
    assert len(old)==35762 and all(current[k]==v for k,v in old.items())
    assert report['v2']==prior['sha256']['field.csv.gz']
    fresh={r['id']:r for r in imp['read']('delta.csv.gz')}
    assert set(fresh)==set(current)-set(old)
    assert all(current[k]==v for k,v in fresh.items())
    assert all(r['hylak_id']==''for r in imp['read']('unlinked.csv.gz'))
    check=json.loads((R/'AlgaDoc-v3/AlgaDoc-validation.json').read_bytes())
    assert check['core_samples']==len(current)and not check['skipped']
    points={r['id']:r for r in imp['read']('event-coordinates.csv.gz')}
    assert len(points)==187 and set(points)<=set(old)
    for k,r in points.items():
        assert r['country']=='Finland'and r['station_kind']=='sampling_event'
        for column in ('source_record','station','hylak_id','metric','unit','value','date','time_local'):
            assert old[k][column]==r[column]
    assert len({r['id']for r in fresh.values() if r['metric']=='turbidity'})==263
    for r in list(fresh.values())+list(points.values()):
        assert not imp['visible'](r,dt.datetime.fromisoformat(r['observed_by_utc'])-dt.timedelta(microseconds=1))
        assert not imp['visible'](r,dt.datetime.fromisoformat(r['date']+'T23:59:59+00:00'))
        if r['country']=='Slovenia':assert not r['time_local']and r['station_kind']=='station_center_only'
    dates=lambda data:{(r['hylak_id'],r['date'])for r in data.values()}
    print('new lake-days',len(dates(current)-dates(old)), 'new lakes',len({r['hylak_id']for r in current.values()}-{r['hylak_id']for r in old.values()}))
    print('accepted',check['core_samples'],'with monitoring',check['accepted'],'excluded',check['skipped'])
    print('added',report['delta'])
    qa=json.loads((R/'AlgaDoc-v3-pair-audit.json').read_bytes())
    for k,h in qa['outputs'].items():assert hashlib.sha256((R/k).read_bytes()).hexdigest()==h
    pairs=list(csv.DictReader((R/'AlgaDoc-v3-pairs.csv').open()))
    details=list(csv.DictReader((R/'AlgaDoc-v3-pixel-checks.csv').open()))
    assert len(pairs)==qa['selected']==len(set(p['id']for p in pairs))==len(set((p['scene'],p['pixel_row'],p['pixel_col'])for p in pairs))
    assert pairs==[r for r in details if r['selected']=='1']
    for p in pairs:
        r=points.get(p['id'])or current[p['id']]
        assert p['station_kind']in ('sampling_event','moored_profiler')and p['station_kind']==r['station_kind']
        assert (p['date'],p['hylak_id'],p['station'],p['lon'],p['lat'])==tuple(r[x]for x in ('date','hylak_id','station','lon','lat'))
        assert p['center_valid']==p['center_inside']==p['selected']==p['passes_qa']=='1'
        assert 0<float(p['field_ug_L'])==float(r['value'])and r['unit']in('µg/L','mg/m³')
        assert float(p['pixel_mg_m3'])>0 and float(p['center_distance_m'])<=220 and float(p['cv_3x3'])<=.2
        assert int(p['usable_3x3'])>=5 and abs(float(p['offset_minutes']))<=180
        if p['country']=='Finland':assert abs(float(p['alternate_offset_minutes']))<=180
        assert dt.datetime.fromisoformat(p['pair_observed_by_utc'])>=dt.datetime.fromisoformat(r['observed_by_utc'])
    print('QA',qa['granules'],qa['screened'],len(pairs),qa['selected_lake_dates'],qa['countries'])
if __name__=='__main__':tests()
