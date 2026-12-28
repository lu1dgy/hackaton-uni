"""Local integrity, topology, time gates, candidate and unit checks."""
import runpy,json,math,datetime as dt,hashlib
from pathlib import Path
root=Path(__file__).resolve().parent
I=runpy.run_path(str(root/'AlgaDoc-import.py'))
F=runpy.run_path(str(root/'AlgaDoc-field.py'))
G=F['G']
a=json.loads((root/'AlgaDoc-audit.json').read_text())
def poly(i,*rings):
    return dict(attributes={'Hylak_id':i},geometry=dict(rings=list(rings)))
outer=[(0,0),(3,0),(3,3),(0,3),(0,0)]
hole=[(1,1),(2,1),(2,2),(1,2),(1,1)]
s=G['Shore']([poly(123,outer,hole)])
assert s.locate((.5,.5))==('123','within')
assert s.locate((1.2,1.2))[0]==s.locate((1,1))[0]==s.locate((3.00001,1))[0]==''
assert G['Shore']([poly(1,outer),poly(2,outer)]).locate((.5,.5))==('','ambiguous')
assert not s.locate((.00001,.5))[0]
rows=list(I['samples'](history=True))
unlinked=list(I['read']('unlinked.csv.gz'))
assert F['stats'](rows)==a['linked'] and F['stats'](unlinked)==a['unlinked']
ids={x['id']:x for x in rows}
assert len(set(x['id'] for x in rows+unlinked))==len(rows+unlinked)
assert not any(x['hylak_id'] for x in unlinked)
assert all(x['hylak_id'] and x['spatial_status']=='within' for x in rows)
assert all(x['country'] not in ('United States','Israel') for x in rows)
for r in rows+unlinked:
    assert '2023-01-01'<=str(dt.date.fromisoformat(r['date']))<='2026-12-27'
    assert math.isfinite(float(r['value'])) and r['unit']==('FNU' if r['country']=='Finland' and r['metric']=='turbidity' else F['UNITS'][r['metric']])
    assert r['license'] and r['source_url'].startswith('https://')
    if r['country']=='Italy':assert r['date']>='2024'
    if r['country']=='China':assert r['flag'].split(';')[0]=='0'
    if r['country']=='Finland' and r['metric']=='chlorophyll':assert r['flag']=='unflagged'
    assert not I['visible'](r,dt.datetime.fromisoformat(r['date']+'T23:59:59+00:00'))
    t=dt.datetime.fromisoformat(r['observed_by_utc'])
    if not r['available_utc']:
        assert not I['visible'](r,t-dt.timedelta(seconds=1))
        assert I['visible'](r,t)
for kwargs in ({},{'history':True,'at':dt.datetime.now(dt.timezone.utc)},{'at':dt.datetime.now()}):
    try:list(I['samples'](**kwargs))
    except ValueError:pass
    else:raise AssertionError('unsafe mode accepted')
pairs=list(I['read']('matches.csv.gz'))
assert len(set((m['id'],m['sensor']) for m in pairs))==len(pairs)
for m in pairs:
    r=ids[m['id']]
    assert all(m[k]==r[k] for k in ('hylak_id','date','station','metric'))
    if m['status']=='potential':assert m['metric']=='chlorophyll' and m['sensor'] in ('olci','glcd')
    else:assert m['status']=='context'
F["satellite"].__globals__["snapshots"]={}
assert [{k:str(v) for k,v in m.items()} for m in F["satellite"](rows)]==pairs
print('OK',len(rows),'linked',len(unlinked),'unlinked',len(pairs),'coincidences')
# Additional safeguards when the dataset is read at an historical forecast origin.
empty={'date':'2023-07-01','available_utc':'','observed_by_utc':''}
t=dt.datetime.fromisoformat('2024-01-01T12:00:00+00:00')
assert not I['visible'](empty,t)
assert not I['visible'](dict(empty,available_utc='2024-01-02T00:00:00+00:00'),t)
assert not I['visible'](dict(empty,date='2024-01-03',available_utc='2023-12-01T00:00:00+00:00'),t)
assert not I['visible'](dict(empty,available_utc='2023-12-01T00:00:00'),t)
assert not list(I['samples'](at=dt.datetime.fromisoformat('2024-01-01T00:00:00Z')))
assert all(r['country']=='China' for r in I['samples'](at=dt.datetime.fromisoformat('2026-01-01T00:00:00Z')))
assert len({tuple(r[k] for k in ('station','date','time_local','depth_top_m','depth_bottom_m','sampling','metric')) for r in rows})==len(rows)
assert all((r['depth_bottom_m']=='' or float(r['depth_bottom_m'])>=float(r['depth_top_m'])) for r in rows)
for k,expected in a['sha256'].items():assert hashlib.sha256((root/('AlgaDoc-'+k)).read_bytes()).hexdigest()==expected
inventory=list(I['read']('coverage.csv.gz'))
assert len(inventory)==len({r['hylak_id'] for r in rows})
assert sum(int(v['rows']) for v in inventory)==len(rows)
assert sum(int(v['days']) for v in inventory)==a['linked']['lake_days']
for country,stats in a['countries'].items():
    assert F['stats']([x for x in rows if x['country']==country])==stats
import csv,collections
with (root/'AlgaDoc-potential.csv').open() as f:potential=list(csv.DictReader(f))
assert sum(int(v['field_n']) for v in potential)==sum(x['status']=='potential' for x in pairs)
assert len(potential)==len({(m['sensor'],m['hylak_id'],m['date'])for m in pairs if m['status']=='potential'})
print('OK temporal guards, independent visits, units, inventory and counts')
