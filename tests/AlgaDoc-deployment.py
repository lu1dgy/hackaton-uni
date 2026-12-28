"""Smoke tests against the isolated Vercel build, with no remote dependencies."""
from pathlib import Path
import sys,importlib.util,json,re
CYRILLIC = re.compile(r'[\u0400-\u052f]')
stage=Path(sys.argv[1]).resolve()
assert (stage/'.algadoc-stage').exists()
public=stage/'public'
icons=('AlgaDoc-mark.svg','favicon.ico','AlgaDoc-mark-180.png')
for icon in icons:
    assert (public/icon).stat().st_size > 0, icon
for page in public.glob('*.html'):
    head=page.read_text().split('</head>',1)[0]
    assert 'rel="icon" href="data:' not in head, page
    assert all(f'href="/{name}"' in head for name in icons), page

spec=importlib.util.spec_from_file_location('AlgaDoc',stage/'api/index.py')
api=importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)
def run(query,expected=200):
    code,body=api.route(query)
    assert code==expected,(query,code,str(body)[:200])
    assert not CYRILLIC.search(json.dumps(body,allow_nan=False,ensure_ascii=False)),query
    return body
s=run('/api/health')
assert s['reference_taxa']>=89 and s['outlook']
run('/api/refresh',401)
run('/api/index?route=coastal&lat=91&lon=30',400)
coast=run('/api/index?route=coastal&lat=1&lon=180')
assert coast['status']=='no_data' and coast['reason']=='dateline' and coast['rows']==[]
assert any(r['source']=='/observations/coastal' and r['destination']=='/api/index?route=coastal'
           for r in json.loads((stage/'vercel.json').read_text())['rewrites'])
assert run('/api/outlook?lake_id=1414')['optical_history']['days']
assert run('/api/outlook?lake_id=16')['field_campaigns']['temperature']>0
assert run('/api/outlook?lake_id=870')['surveys']['temperature']
assert run('/api/outlook?lake_id=1354173')['station_archive']['country']=='Italy'
assert run('/api/outlook?lake_id=1354173&series=1')['series']
assert run('/api/outlook?lake_id=66')['toxin_monitoring']['country']=='Canada'
assert run('/api/outlook?lake_id=1355737')['station_archive']['country']=='France'
assert 'MIT License' in run('/api/outlook?lake_id=1261&series=1')['license_notice']
assert run('/api/outlook?lake_id=1414&date=2022-06-05')['replay']
assets = stage/'public/assets'
assert len(json.loads((assets/'AlgaDoc-taxa.json').read_bytes())) == s['reference_taxa']
for path in assets.rglob('*.json'):
    data = json.loads(path.read_bytes())
    if path == assets/'world.json':
        # Aliases support multilingual input. Results use the English name.
        for lake in data:
            lake.pop('aliases',None)
    assert not CYRILLIC.search(json.dumps(data,ensure_ascii=False)),path
assert not (stage/'public/modules').exists()
print(s['version'],s['server_date'],s['reference_taxa'],s['archive']['counts'])
