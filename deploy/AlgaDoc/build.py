"""Assemble an explicit Vercel deployment outside AlgaDoc's source and private workspaces."""
import json,re,shutil,sys,subprocess
from pathlib import Path
here=Path(__file__).resolve().parent
root=here.parents[1]
app=root/'design/globe'
out=Path(sys.argv[1]).resolve()
if out==root or out in root.parents or root in out.parents:raise ValueError('Use a separate staging directory')
subprocess.run([sys.executable, '-B', str(root/'modules/outlook/taxa.py'), '--check'], check=True)
out.mkdir(exist_ok=True,parents=True)
stamp=out/'.algadoc-stage'
if not stamp.exists() and any(out.iterdir()):raise ValueError('Stage must be empty on first build')
stamp.touch()
for name in ('api','public','design','modules','lib'):
    if (out/name).exists():shutil.rmtree(out/name)
def add(src,dst):
    dst.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(src,dst)
add(here/'vercel.json',out/'vercel.json')
add(here/'api/index.py',out/'api/index.py')
for src in (here/'lib').iterdir():add(src,out/'lib'/src.name)
(out/'requirements.txt').write_text((app/'requirements.txt').read_text()+'\nvercel-cache==0.9.1\n')
(out/'.python-version').write_text('3.12\n')
for f in app.iterdir():
    if f.suffix in ('.js','.css','.html','.json'):add(f,out/'public'/f.name)
for name in ['fonts','assets']:
    for f in (app/name).rglob('*'):
        if f.is_file() and f.suffix.lower() in ('.png','.json','.bin','.woff2','.txt','.css','.jpg','.jpeg','.webp','.svg'):
            add(f,out/'public'/f.relative_to(app))
# Use the complete AlgaDoc mark on every hosted page, including standalone tools.
logo=root/'design/AlgaDoc-logo'
public=out/'public'
for name in ('AlgaDoc-logo.svg','AlgaDoc-logo-inverse.svg'):
    add(logo/name,public/'AlgaDoc-logo'/name)
add(logo/'AlgaDoc-mark.svg',public/'AlgaDoc-mark.svg')
add(logo/'AlgaDoc-mark.ico',public/'favicon.ico')
add(logo/'AlgaDoc-mark-180.png',public/'AlgaDoc-mark-180.png')
icons='''<link rel="icon" type="image/x-icon" href="/favicon.ico">
<link rel="icon" type="image/svg+xml" sizes="any" href="/AlgaDoc-mark.svg">
<link rel="apple-touch-icon" sizes="180x180" href="/AlgaDoc-mark-180.png">
'''
for page in public.glob('*.html'):
    html=re.sub(r'<link rel="icon" href="data:image/svg\+xml,[^"]*">\n?', '', page.read_text())
    page.write_text(html.replace('</head>',icons+'</head>',1))
index=public/'index.html'
bootstrap='<script>window.AlgaDocHosted=true;</script>'
if shutil.which('node') and subprocess.run(['node','-e',"require.resolve('sharp')"],cwd=here,stderr=subprocess.DEVNULL).returncode==0:
    subprocess.run(['node',str(here/'textures.cjs'),str(out/'public/assets')],check=True)
    bootstrap+='<script>window.AlgaDocProgressive=true;</script>'
index.write_text(index.read_text().replace('</head>',bootstrap+'</head>'))
for module in ['scenes','observations','outlook']:
    add(app/(module+'.py'),out/f'design/globe/{module}.py')
for f in (root/'modules').rglob('*.py'):
    if any(s in f.parts for s in ('tests','history','examples','reference')):continue
    if f.parent.name=='outlook' and f.stem not in {'__init__','forecast','level_series','level_effect','ndci','enso','enso_index','enso_weather','features','sources','prepare','archive','score','field','spatial','evidence','fresh','thermal','updated','olci','coastal','live','modelfeatures','secondary','align','anomalies','watertrend','water_weather','power','relative','aqua_model','alpine_live'}:continue
    add(f,out/f.relative_to(root))
add(root/'modules/risk/config.json',out/'modules/risk/config.json')
add(root/'modules/risk/species.json',out/'modules/risk/species.json')
for f in (root/'modules/outlook/data').iterdir():
    if f.name.startswith('AlgaDoc-') and f.name.endswith(('.json','.json.gz','.zip')) and f.name not in ('AlgaDoc-ERA5.zip','AlgaDoc-regional.zip','AlgaDoc-POWER.zip','AlgaDoc-GFQA.zip','AlgaDoc-Ontario.json.gz','AlgaDoc-Atitlan.json.gz','AlgaDoc-Africa.json.gz','AlgaDoc-Yangtze.json.gz'):
        add(f,out/'modules/outlook/data'/f.name)
add(root/'modules/outlook/data/AlgaDoc-outlook.csv',out/'public/AlgaDoc-outlook.csv')
for suffix in ['level-test.json','enso-test.json','roni.json','water-audit.json','coverage.csv','growth.json','hydrology.json','periods.csv','aqua-trial.json','aqua-season.json','season-check.json','history-age.json','lag-test.json','alpine.json','OC3-alerts.json','flow-audit.json','GLCD-history.json','GLCD-comparison.csv','chlorophyll.csv','chlorophyll.json','monitoring.json','optical.csv','2024-test.json','relative.json','optical-audit.json','station-import.json','surveys.json','water-weather.json','Victoria-audit.json','coverage.json','support.json','observation-audit.json','GEMS-audit.json','regions.json','water-trends.json','anomalies.json','benchmarks.json','water-scores.json','GLCD-validation.json','alignment.json','transfer.json']:
    name='AlgaDoc-'+suffix
    add(root/'modules/outlook/data'/name,out/'public'/name)
print('AlgaDoc',sum(f.stat().st_size for f in out.rglob('*') if f.is_file())//1024,'KiB')
