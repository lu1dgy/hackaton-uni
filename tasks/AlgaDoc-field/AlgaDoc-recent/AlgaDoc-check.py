"""Offline tests. Optional independent parity, duplicate preflight and isolated importer validation."""
from pathlib import Path
from collections import Counter,defaultdict
from datetime import datetime,timezone,timedelta
import hashlib,runpy,csv,json,gzip,io,zipfile,math,sys,ast,contextlib,tempfile

ROOT=Path(__file__).resolve().parent
D=ROOT.parents[2]/'modules/outlook/data'
RAW=Path.home()/'.cache/algadoc/parallel/AlgaDoc-recent'
imp=runpy.run_path(str(ROOT/'AlgaDoc-import.py'))
def sha(b):return hashlib.sha256(b).hexdigest()
def check():
    rows=list(imp['samples'](history=True))
    unlinked=list(imp['read']('unlinked.csv.gz'))
    merged={r['id']:r for _,p in imp['bundles']() for r in p['records']}
    assert len(rows)==len(merged)==1663 and all(merged[r['id']]==r for r in rows)
    assert len(unlinked)==680 and all(not r['hylak_id']for r in unlinked)
    assert len({r['id'] for r in rows+unlinked})==2343
    assert Counter(r['metric']for r in rows)=={'chlorophyll':611,'secchi':491,'turbidity':561}
    assert len({r['hylak_id'] for r in rows})==18
    assert len({r['station']for r in rows})==62
    assert len({(r['hylak_id'],r['date'])for r in rows})==124
    assert len({(r['station'],r['date'])for r in rows})==491
    assert len({(r['station'],r['date'],r['time_local'],r['depth_top_m'],r['metric'])for r in rows})==1663
    assert Counter(r['date'][:4]for r in rows if r['metric']=='chlorophyll')=={'2025':337,'2026':274}
    assert sum(r['metric']=='chlorophyll'and r['depth_top_m']=='0.5' for r in rows)==491
    for r in rows+unlinked:
        assert r['station_kind']=='station_center_only' and r['pixel_eligible']=='0' and not r['available_utc']
        assert math.isfinite(float(r['value'])) and float(r['value'])>0
        assert r['unit']==dict(chlorophyll='µg/L',secchi='m',turbidity='NTU')[r['metric']]
        assert r['source_unit'].replace('μ','µ')==r['unit']
        assert r['depth_top_m']==r['depth_bottom_m']
        assert (r['depth_top_m']=='')==(r['metric']=='secchi')
        t=datetime.fromisoformat(r['observed_by_utc'])
        assert imp['visible'](r,t) and not imp['visible'](r,t-timedelta(seconds=1))
    assert not list(imp['samples'](at=datetime(2026,12,27,tzinfo=timezone.utc)))
    for bad in [{},{'at':datetime(2026,12,28)},{'history':True,'at':datetime.now(timezone.utc)}]:
        try:list(imp['samples'](**bad))
        except ValueError:pass
        else:raise AssertionError('Invalid cutoff')
    print('Offline OK. 1663 valid, 680 outside polygons, 18 reservoirs, 62 stations, 124 lake-days.')
    return rows
def geometry(rows):
    """Ray crossing over original vertices, independently of GEOS."""
    meta=json.loads((ROOT/'AlgaDoc-audit.json').read_bytes())
    for src in meta['inputs']:assert sha((RAW/('AlgaDoc-'+src['key'])).read_bytes())==src['sha256']
    geo=json.loads((RAW/'AlgaDoc-tw-geo.json').read_bytes())
    parts=[]
    for f in geo['features']:
        for ring in f['geometry']['rings']:
            assert ring[0]==ring[-1]
            x,y=zip(*ring)
            parts.append((str(f['attributes']['Hylak_id']),min(x),min(y),max(x),max(y),ring))
    pts={(float(r['lon']),float(r['lat']),r['hylak_id']) for r in rows+list(imp['read']('unlinked.csv.gz'))}
    for x,y,lake in pts:
        hits=Counter()
        for k,lo,la,hi,ha,ring in parts:
            if not(lo<=x<=hi and la<=y<=ha):continue
            for (a,b),(c,d) in zip(ring,ring[1:]):
                if (b>y)!=(d>y) and x<a+(c-a)*(y-b)/(d-b):hits[k]+=1
        assert {k for k,n in hits.items() if n%2}==({lake}if lake else set())
    print('All station locations independently verified:',len(pts))
def lookup(name):
    p=D/('AlgaDoc-'+name+'.json')
    return json.loads(p.read_bytes() if p.exists() else gzip.decompress(p.with_suffix('.json.gz').read_bytes()))
def baseline(rows):
    lakes={r['hylak_id']for r in rows}
    comparison={}
    for k in ['field-index','lakes','more-lakes','insitu','optical-sites','GLCD-archive','GEMS-index']:
        comparison[k]=sorted(lakes&set(lookup(k)))
    for k in ['GEMS-recent','measurements','GLCD','monitoring','surveys','stations','field-samples']:
        with zipfile.ZipFile(D/('AlgaDoc-'+k+'.zip'))as z:
            comparison[k]=sorted(lakes&{x.rsplit('/',1)[-1]for x in z.namelist()})
    assert not any(comparison.values()),comparison
    assert not lakes&{str(x[0])for x in lookup('GEMS-stations').values()}
    print('No lake ID overlaps with pre-import field, GEMS and satellite indices.')
    return comparison
def dryrun(rows):
    # Run only the actual run() definition with a separate scratch DATA path, without imports from the project.
    source=(D.parent/'field_import.py').read_bytes()
    tree=ast.parse(source)
    keep=[]
    allowed={'collections','functools','pathlib','math','io','csv','json','datetime','gzip','hashlib','zipfile','shapely'}
    for stmt in tree.body:
        if isinstance(stmt,ast.ImportFrom):
            if stmt.level:continue
            assert stmt.module in allowed
        elif isinstance(stmt,ast.Import):assert all(m.name in allowed for m in stmt.names)
        elif isinstance(stmt,ast.Assign):
            if stmt.targets[0].id!='METRICS':continue
        elif isinstance(stmt,ast.FunctionDef):assert stmt.name=='run'
        elif isinstance(stmt,ast.If):continue
        else:assert isinstance(stmt,ast.Expr)
        keep.append(stmt)
    tree.body=keep
    with tempfile.TemporaryDirectory(prefix='AlgaDoc-test-',dir=RAW) as tmp:
        folder=Path(tmp)
        monitored=lookup('monitoring')
        with zipfile.ZipFile(D/'AlgaDoc-monitoring.zip')as z,zipfile.ZipFile(folder/'AlgaDoc-monitoring.zip','w',compression=zipfile.ZIP_DEFLATED)as out:
            for name in z.namelist():out.writestr(name,z.read(name))
            for name,bundle in imp['bundles']():
                assert name not in z.namelist()
                out.writestr(name,json.dumps(bundle,ensure_ascii=False))
                monitored['field']['rows']+=len(bundle['records'])
        index={}
        def save(k,v):
            assert k=='field-index'
            index.update(v)
        ns=dict(DATA=folder,SOURCE=ROOT.parent/'AlgaDoc-v3',RAW=RAW.parent/'AlgaDoc-field',save=save,
                read=lambda k:monitored if k=='monitoring'else lookup(k),utc=lambda:datetime.now(timezone.utc).date())
        exec(compile(tree,'AlgaDoc-isolated-import','exec'),ns)
        with contextlib.redirect_stdout(io.StringIO()):ns['run']()
        info=json.loads((folder/'AlgaDoc-station-import.json').read_bytes())
        assert not info['skipped']
        with zipfile.ZipFile(D/'AlgaDoc-field-samples.zip')as old,zipfile.ZipFile(folder/'AlgaDoc-field-samples.zip')as new:
            for i in old.namelist():assert json.loads(old.read(i))==json.loads(new.read(i))
            fresh={r['id']:r for i in set(new.namelist())-set(old.namelist()) for r in json.loads(new.read(i))}
            assert fresh=={r['id']:r for r in rows}
            assert all(index[i]['only_station_centres'] for i in {r['hylak_id']for r in rows})
        output=dict(source_sha256=sha(source),baseline_zip_sha256=sha((D/'AlgaDoc-field-samples.zip').read_bytes()),
                    accepted=info['accepted'],baseline_retained=info['accepted']-len(rows),added=len(rows),skipped=info['skipped'])
        print(output)
        return output
if __name__=='__main__':
    if not __debug__:raise RuntimeError('Run with assertions enabled')
    data=check()
    if '--full'in sys.argv:
        geometry(data)
        result=dict(existing_ID_matches=baseline(data),isolated_import=dryrun(data))
        if '--save'in sys.argv:
            tmp=ROOT/'AlgaDoc-validation.part'
            tmp.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
            tmp.replace(ROOT/'AlgaDoc-validation.json')
