"""Pure read-only preflight. Never import or run the main export task."""
from pathlib import Path
import json,ast,hashlib,runpy,io,zipfile,collections
import shapely,numpy as np
root=Path(__file__).resolve().parent
F=runpy.run_path(str(root/'AlgaDoc-field.py'))
I=runpy.run_path(str(root/'AlgaDoc-import.py'))
manifest=json.loads((root/'AlgaDoc-audit.json').read_bytes())
def sha(b):return hashlib.sha256(b).hexdigest()
for item in manifest['inputs']:
    assert sha(F['file'](item['key']).read_bytes())==item['sha256']
code=(F['D'].parent/'field_import.py').read_bytes()
# Extract literal guards from source as data. Do not run any shared script.
tree=ast.parse(code)
units=next(ast.literal_eval(x.value) for x in tree.body if isinstance(x,ast.Assign) and any(getattr(t,'id','')=='METRICS' for t in x.targets))
licenses=next(ast.literal_eval(x.comparators[0]) for x in ast.walk(tree) if isinstance(x,ast.Compare) and isinstance(x.ops[0],ast.NotIn) and ast.unparse(x.left)=="r['license']")
archive=F['file']('field-samples.zip',F['D']).read_bytes()
with zipfile.ZipFile(io.BytesIO(archive)) as z:
    imported={r['id']:r for n in z.namelist() for r in json.loads(z.read(n))}
baseline=json.loads(F['file']('initial-import.json').read_bytes())
initial=set(baseline['ids'])
rows=list(I['samples'](history=True))
ids={r['id'] for r in rows}
assert initial<=ids
by_geo=collections.defaultdict(set)
for r in rows:by_geo[r['geometry_file']].add((float(r['lon']),float(r['lat']),r['hylak_id']))
# Two independent membership tests. Native source parity and vectorised ray crossing
# over original vertices, even in rings which touch themselves at isolated vertices.
def parity(x,y,ring):
    a=np.asarray(ring,dtype=float)
    x1,y1=a[:-1].T
    x2,y2=a[1:].T
    k=(y1>y)!=(y2>y)
    return int(np.count_nonzero(x<x1[k]+(x2[k]-x1[k])*(y-y1[k])/(y2[k]-y1[k]))%2)
for key,points in by_geo.items():
    d=json.loads(F['file'](key).read_bytes())
    raw={str(o['attributes']['Hylak_id']):o['geometry']['rings'] for o in d['features']}
    pairs=[(i,g) for i,rings in raw.items() for g in rings]
    polys=[shapely.Polygon(ring) for i,ring in pairs]
    index=shapely.STRtree(polys)
    for x,y,i in points:
        p=shapely.Point(x,y)
        keys=index.query(p)
        native=collections.Counter(pairs[j][0] for j in keys if polys[j].contains(p))
        assert [k for k,v in native.items() if v%2]==[i],(x,y,i)
        assert sum(parity(x,y,pairs[j][1]) for j in keys if pairs[j][0]==i)%2,(x,y,i)
def identity(r):
    return tuple(r[k] for k in 'hylak_id station date time_local depth_top_m depth_bottom_m sampling metric value unit method'.split())
known={identity(r) for r in imported.values()}
passed=[];marked=collections.Counter();seen=set()
for r in rows:
    k=identity(r)
    if r['license'] not in licenses:marked['license_review']+=1;continue
    if r['unit'] not in units[r['metric']]:marked['unit_review']+=1;continue
    if k in seen:marked['duplicate']+=1;continue
    seen.add(k)
    if r['id'] in imported:assert identity(imported[r['id']])==k
    passed.append(r)
new=[r for r in passed if r['id'] not in imported and identity(r) not in known]
F['write']('delta.csv.gz',F['FIELDS'],new)
report=dict(initial_sha256=baseline['sha256'],initial=len(initial),initial_retained=len(ids&initial),
            new_vs_initial=F['stats']([r for r in rows if r['id'] not in initial]),
            accepted_new_vs_initial=F['stats']([r for r in passed if r['id'] not in initial]),
            shared_sha256=sha(archive),code_sha256=sha(code),shared_rows=len(imported),
            shared_retained=len(ids&set(imported)),checked_points=sum(map(len,by_geo.values())),
            passed=F['stats'](passed),excluded=marked,delta=F['stats'](new),
            delta_sha256=sha((root/'AlgaDoc-delta.csv.gz').read_bytes()),
            field_sha256=manifest['sha256']['field.csv.gz'])
F['save']('compat.json',report)
print('checked',report['checked_points'],'current',len(imported),'accepted',len(passed),'delta',len(new),'excluded',marked)
