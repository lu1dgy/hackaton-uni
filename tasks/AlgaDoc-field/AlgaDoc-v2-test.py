"""Offline invariants for the field package, including temporal availability and group integrity."""
from pathlib import Path
from collections import Counter
import runpy,datetime as dt,json,hashlib,csv,sys
R=Path(__file__).resolve().parent
def read(version):
    root=R/('AlgaDoc-'+version) if version else R
    i=runpy.run_path(str(root/'AlgaDoc-import.py'))
    audit=json.loads((root/'AlgaDoc-audit.json').read_bytes())
    records=list(i['samples'](history=True))
    ids={r['id']:r for r in records}
    assert len(ids)==len(records)==audit['linked']['rows']
    if version:
        review=json.loads((root/'AlgaDoc-validation.json').read_bytes())
        assert review['core_samples']==len(records) and not review['skipped']
        for name,digest in audit['sha256'].items():
            assert hashlib.sha256((root/('AlgaDoc-'+name)).read_bytes()).hexdigest()==digest
    return i,ids
v1,base=read('')
previous=base
orphan={r['id']:r for r in v1['read']('unlinked.csv.gz')}
for v,n in [('events',24420),('centres',35433),('global',35762)]:
    imp,records=read(v)
    assert len(records)==n and all(records[k]==r for k,r in previous.items())
    assert {r['id'] for r in imp['read']('delta.csv.gz')}==set(records)-set(base)
    leftover={r['id']for r in imp['read']('unlinked.csv.gz')}
    assert not leftover&records.keys() and orphan.keys()-records.keys()<=leftover
    for k in records.keys()-previous.keys():
        r=records[k]
        assert not imp['visible'](r,dt.datetime.fromisoformat(r['observed_by_utc'])-dt.timedelta(seconds=1))
        if k in orphan:
            for field in ('date','station','source_record','metric','value','unit','method'):assert r[field]==orphan[k][field]
        if r['station_kind']=='station_center_only':
            assert r['lon']==orphan[k]['lon'] and r['lat']==orphan[k]['lat'] and float(r['radius_m'])<=200
    print(v,n,len(leftover),n-len(previous))
    previous=records
pairs=list(csv.DictReader((R/'AlgaDoc-v2-pairs.csv').open()))
assert len({r['id']for r in pairs})==len({(r['scene'],r['pixel_row'],r['pixel_col'])for r in pairs})==len(pairs)
for r in pairs:
    a=records[r['id']]
    assert a['metric']=='chlorophyll' and a['station_kind']=='sampling_point' and a['unit']=='µg/L'
    assert all(r[f]==a[f]for f in ('date','station','lon','lat','hylak_id'))
    assert float(a['value'])==float(r['field_ug_L']) and float(r['pixel_mg_m3'])>0
    assert abs(float(r['offset_minutes']))<=180 and int(r['usable_3x3'])>=5 and float(r['cv_3x3'])<=.2 and float(r['center_distance_m'])<=220
    assert r['selected']==r['passes_qa']==r['center_inside']==r['center_valid']=='1'
    assert dt.datetime.fromisoformat(r['pair_observed_by_utc'])>=dt.datetime.fromisoformat(a['observed_by_utc'])
print('olci',len(pairs),Counter(r['date']for r in pairs))
