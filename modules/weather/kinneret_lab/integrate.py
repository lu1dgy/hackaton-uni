"""Build a non-destructive AlgaDoc preview and a source patch for the pinned release."""
import argparse
import csv
import difflib
import hashlib
import json
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = '044075b15705b1283ca4d7bf57b881ce7048daec'
SHA = 'e56efa44603ef518c808f56f1091c9b5a21aee81ce6d23bb91964b1a31f013de'
ARCHIVE = '5aa00bebf734567ea7dab9befa9beed43a4ba91f4b2c7177d2495f36895ab788'


def data():
    metrics=json.loads((HERE/'metrics.json').read_text())
    choice=metrics['validation_choice']
    labels={'season':'Seasonal median','weather_only':'Weather',
            'lagged_biology_experimental':'Weather + biomass',
            'all_iolr_experimental':'All variables','last_or_season':'Last sample'}
    scores=metrics['historical_test']['scores']
    with (HERE/'predictions.csv').open(newline='') as f:
        rows=[[r['cutoff'],r['target_date'],float(r[choice]),float(r['observed']),float(r['season'])]
              for r in csv.DictReader(f) if r['split']=='historical_test']
    if len(rows)!=108 or choice!='lagged_biology_experimental' or min(scores,key=lambda k:scores[k]['mae'])!='season':
        raise ValueError('Review narrative for a new model release')
    warning=json.loads((HERE/'warning.json').read_text())
    with (HERE/'warning.csv').open(newline='') as f:
        signals=list(csv.DictReader(f))
    if [(r['cutoff'],r['target'],float(r['actual'])) for r in signals]!=[(r[0],r[1],r[3]) for r in rows]:
        raise ValueError('Different historical dates or targets')
    if warning['selected']!='month':
        raise ValueError('Review presentation for new rule')
    flags=[[r['alert']=='True',r['high']=='True',r['simulated_ndci_day'],
            float(r['simulated_ndci_delta']) if r['simulated_ndci_delta'] else None] for r in signals]
    return dict(rows=rows,flags=flags,snapshot=warning['snapshot'],
                results=warning['models']['month']['historical_test'],scores=[[label,scores[k]['mae']] for k,label in labels.items()])


def patch(js):
    if hashlib.sha256(js.encode()).hexdigest()!=SHA:
        raise ValueError('Unexpected outlook.js. Use '+BASE)
    code=(HERE/'panel.js').read_text().replace('__STUDY_DATA__',json.dumps(data(),allow_nan=False,separators=(',',':')))
    return js.replace('const lakeOutlook=(()=>{','const lakeOutlook=(()=>{\n'+code,1).replace(
        '   paint(r.spatial);',"   paint(r.spatial);\n   mountKinneretStudy(el('view'), r);",1)


def build(root,out):
    src=root/'design/globe'
    js=(src/'outlook.js').read_text()
    modified=patch(js)
    raw=(src/'assets/AlgaDoc-outlook.json').read_text()
    if hashlib.sha256(raw.encode()).hexdigest()!=ARCHIVE:
        raise ValueError('Wrong outlook snapshot')
    book=json.loads(raw)
    sample={k:{'1414':book[k]['1414']} for k in ('catalogue','examples')}
    sample['issued']=book['issued']
    # Standalone view keeps the real draw function and Jan/Feb cards. No API calls.
    boot=modified.replace("const server=location.protocol.startsWith('http')","const server=false")
    styles='\n'.join((src/p).read_text() for p in ['style.css','outlook.css'])
    contents=json.dumps(sample,separators=(',',':')).replace('<',r'\u003c')
    html="""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AlgaDoc · Kinneret historical test</title>
<style>"""+styles+"""
#outlook .ol-bar,#ol-view>:not(.ol-heading,.ol-intro,.ol-pair,#kinneret-lab){display:none!important}
#outlook{max-height:96dvh}#outlook .ol-content{padding-block:20px}
#outlook .ol-content:before{content:"AlgaDoc   /   Offline snapshot · 28 Dec 2026";display:block;color:var(--leaf);font:12px var(--mono);margin-bottom:14px}
#openForecasts{display:block;margin:30px auto;padding:15px;border:1px solid var(--edge);border-radius:14px}
</style><body><button id="openForecasts" hidden>Open Kinneret study</button><button hidden id="openOutlook"></button>
<noscript><div style="margin:5vw;line-height:1.6;max-width:680px">
<h2>Kinneret · Historical test</h2>
<p>Microcystis flos-aquae · Station A · 108 weeks in 2017–2020. Historical research only.</p><p>Seasonal screen detected 4 of 7 high samples with 17 false alerts. No live species forecast.</p>
<p>Mean absolute error on the normalized scale</p>
<p>Seasonal median 0.01030<br>Weather and past biomass 0.01090<br>Weather alone 0.01171</p>
<p>Open in a browser with JavaScript to explore each date.</p></div></noscript>
<script>document.getElementById("openForecasts").hidden=false;window.atlasFiles={'assets/AlgaDoc-outlook.json':"""+contents+"""};
const taxonReference={panel:()=>'<details id="taxon-ref"></details>',connect:()=>{}};
</script><script>"""+boot.replace('window.addEventListener(\'hashchange\',linked);linked();',
        "document.getElementById('openForecasts').onclick=()=>open({lakeId:1414});open({lakeId:1414});")+"""</script></body></html>"""
    out.mkdir(exist_ok=True,parents=True)
    name='design/globe/outlook.js'
    (out/'kinneret.patch').write_text(''.join(difflib.unified_diff(js.splitlines(True),modified.splitlines(True),'a/'+name,'b/'+name)))
    (out/'AlgaDoc-Kinneret.html').write_text(html,encoding='utf-8')


def full_preview(root, out):
    """Copy the built static site to a NEW folder. Never edit the source checkout."""
    public=(root/'AlgaDoc-site/public').resolve()
    if out.resolve().is_relative_to(public) or out.exists():
        raise ValueError('Provide a new output path outside the source site')
    modified=patch((public/'outlook.js').read_text())
    if not (public/'index.html').is_file():
        raise ValueError('Missing site entry point')
    shutil.copytree(public,out)
    (out/'outlook.js').write_text(modified,encoding='utf-8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('production',type=Path)
    parser.add_argument('--out',type=Path,default=HERE)
    parser.add_argument('--copy-site',type=Path,help='New destination for the patched static site')
    args=parser.parse_args()
    build(args.production,args.out)
    if args.copy_site:
        full_preview(args.production,args.copy_site)
