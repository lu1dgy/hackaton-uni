"""Offline consistency checks, optional independent reconstruction of the pre-import coverage set."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from hashlib import sha256
from decimal import Decimal
import ast, runpy, csv, gzip, json, sys

R=Path(__file__).resolve().parent
if not __debug__: raise RuntimeError('Run with assertions enabled')
api=runpy.run_path(str(R/'AlgaDoc-read.py'))
rows=api['rows']
good=rows(history=True)
bad=list(csv.DictReader((R/'AlgaDoc-excluded.csv').open(encoding='utf8',newline='')))
summary=json.loads((R/'AlgaDoc-audit.json').read_bytes())
for path,h in summary['sha256'].items(): assert sha256((R/path).read_bytes()).hexdigest()==h
assert len({r['uid'] for r in good+bad})==292
assert len({r['uid'].rsplit('-',1)[0] for r in good+bad})==79
assert all(r['excluded_reason'] and r['coverage_eligible']=='0' for r in bad)
assert Counter(r['excluded_reason'] for r in bad)==dict(reported_total=24,canal=4,control=2,repeat=2,zero_below_lor=1)
assert len({(r['hylak_id'],r['day']) for r in good})==67
assert len({(r['station'],r['day']) for r in good})==75
assert len({r['station'] for r in good})==8
assert Counter(r['hylak_id'] for r in good)=={'1180':255,'162603':4}
assert Counter(r['qualifier'] for r in good)==dict(lt_lor=241,numeric=18)
assert Counter(r['report_year'] for r in good)=={'2023':40,'2024':96,'2025':123}
for r in good+bad:
    assert r['unit']=='µg/L' and r['reporting_limit']=='1' and not r['detection_limit'] and not r['quantification_limit']
    assert not any(r[k] for k in ('lat','lon','sample_time','depth_m','available_utc'))
    assert r['verified_sample_point']==r['pixel_eligible']=='0' and r['scope']=='site_sample'
    if r['station']=='Toome Canal':
        assert not r['hylak_id']
    else:
        assert r['hylak_id']==('162603' if 'Newferry' in r['station'] else '1180')
    if r['raw_result'] in ('<LOR','0'): assert not r['reported_number']
    else: assert Decimal(r['reported_number'])==Decimal(r['raw_result'].replace(',',''))>=1
    if r['raw_result']=='0': assert (r['day'],r['fraction'],r['analyte'],r['excluded_reason'])==('2025-07-28','intracellular','microcystin-LR','zero_below_lor')
    if r['coverage_eligible']=='1':
        assert r['station_raw'] not in ('Gawleys Gate rep 2','Gawleys Gate control','Toome Canal')
        assert r['fraction'] in ('intracellular','extracellular')
        assert r['analyte']=='microcystins' or (r['analyte']=='microcystin-LR' and r['report_year']!='2023')
# Visual review against rendered tables, with date / column anchors independent of PDFKit parsing.
nums={(r['day'],r['station'],r['uid'].split('-')[-1]):r['raw_result'] for r in good if r['reported_number']}
rea='Rea’s Wood'
assert nums=={
    ('2023-09-21',rea,'c1'):'5.5',('2023-10-31',rea,'c2'):'1.7',
    ('2023-10-11','Newferry Quay Lough Beg','c1'):'19.38',('2023-10-31','Newferry Quay Lough Beg','c1'):'4,090.00',
    ('2023-10-11','South Lennymore Bay','c1'):'47,426.16',('2023-10-31','South Lennymore Bay','c1'):'53,494.40',
    ('2023-10-31','South Lennymore Bay','c2'):'100.30',
    ('2024-08-02',rea,'c1'):'405.5',('2024-08-02',rea,'c2'):'26.8',('2024-08-02',rea,'c3'):'175',('2024-08-02',rea,'c4'):'13',
    ('2025-07-28',rea,'c2'):'44.3',('2025-07-28',rea,'c4'):'39.2',
    ('2025-08-11',rea,'c1'):'61.4',('2025-08-11',rea,'c2'):'52.4',('2025-08-11',rea,'c3'):'27.5',('2025-08-11',rea,'c4'):'18.6',
    ('2025-09-25',rea,'c2'):'1.2'}
for r in good:
    c=int(r['uid'].split('-c')[-1])
    assert r['fraction']==('intracellular' if c in (1,3) else 'extracellular')
    assert r['analyte']==('microcystins' if c<3 else 'microcystin-LR')
for invalid in ({},{'as_of':datetime(2025,1,1)},{'history':True,'as_of':datetime.now(timezone.utc)}):
    try:rows(**invalid)
    except ValueError:pass
    else:raise AssertionError('Ambiguous time mode accepted')
assert rows(as_of=datetime(2025,12,31,tzinfo=timezone.utc))==[]
for t in sorted({datetime.fromisoformat(r['observed_by_utc']) for r in good}):
    assert rows(as_of=t)==[r for r in good if datetime.fromisoformat(r['observed_by_utc'])<=t]
calls=list(api['coverage'](history=True))
assert len(calls)==259 and all(k==12 and src=='DAERA Northern Ireland' and n==1 and start==end and c=='United Kingdom'
                              for k,src,kind,n,start,end,i,c,site in calls)
print('OK. 259 fields (241 <LOR, 18 numeric), 75 site-days, 67 lake-days, 2 waterbodies, 33 excluded.')
if '--baseline' in sys.argv:
    shared=R.parents[2]/'modules/outlook'
    def read(key):
        with gzip.open(shared/'data'/('AlgaDoc-'+key+'.json.gz')) as f:return json.load(f)
    # Check the current callback interface syntactically, without importing the shared module.
    node,=[n for n in ast.walk(ast.parse((shared/'ledger.py').read_text())) if isinstance(n,ast.FunctionDef) and n.name=='add' and len(n.args.args)>=9]
    assert [a.arg for a in node.args.args][:9]==['k','src','kind','n','start','end','i','c','site']
    link={uid:str(i) for i,row in read('insitu').items() for uid in row.get('nla',[])}
    baseline={'9'}|set(read('test-coverage'))  # NOAA GLERL/Stone, ARS and Ontario
    baseline.update(link[uid] for uid,r in read('NLA').items() if uid in link and
                    any(v.get('RESULT') and not v.get('QA_FLAG') and not v.get('NARS_FLAG') for v in r['toxins'].values()))
    ni={a[6] for a in calls}
    print('Baseline subset:',len(baseline),'overlap:',sorted(ni&baseline),'new:',sorted(ni-baseline),'union:',len(ni|baseline))
