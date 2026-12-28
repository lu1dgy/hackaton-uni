"""Retrieve DAERA reports and full HydroLAKES geometry, for waterbody overlap checks."""
from pathlib import Path
from urllib.parse import urljoin,urlencode
import runpy,re,json,os,sys,subprocess,hashlib
R=Path(__file__).resolve().parent
F=runpy.run_path(str(R/'AlgaDoc-toxin-fetch.py'));raw=F['raw'];get=F['get']
root='https://www.daera-ni.gov.uk'
def reports():
    index=get('ni-list.html',root+'/publications/blue-green-algae-monitoring-northern-ireland-bathing-waters-summary-reports')
    files=[urljoin(root,p)for p in re.findall('href="([^"]+)"',index.read_text())if 'pdf'in p.lower()or'copyright'in p.lower()]
    for p in files:
        if 'copyright'in p:get('ni-license.html',p)
    for year in ('2025','2023','2024'):
        p,=[url for url in files if re.search(year+r'(%20|-|\.)',url.split('/')[-1])]
        print(year,p.split('/')[-1],flush=True)
        get('ni-'+year+'.pdf',p,32_000_000)
def hydro():
    h='https://services5.arcgis.com/caWDr9qv9f34KIAZ/arcgis/rest/services/HydroLAKES_Polygons/FeatureServer/0/query'
    w='https://services-eu1.arcgis.com/kswen6BYexuc1SUk/arcgis/rest/services/Lake_Water_Bodies_2016/FeatureServer/0/query'
    for k,u,fields in [('wfd',w,'*'),('hydro',h,'Hylak_id,Lake_name,Country,Lake_area')]:
        q=dict(geometry='-6.8,54.4,-6.1,54.89',geometryType='esriGeometryEnvelope',inSR=4326,
               spatialRel='esriSpatialRelIntersects',where='1=1',outFields=fields,returnGeometry='true',outSR=4326,f='geojson')
        p=get('ni-'+k+'.geojson',u+'?'+urlencode(q))
        print(k,len(json.loads(p.read_bytes())['features']),flush=True)
def pages():
    for year in ('2023','2024','2025'):
        src=raw('ni-'+year+'.pdf')
        if not src.exists():continue
        b=subprocess.check_output(['osascript','-l','JavaScript',str(R/'AlgaDoc-pdf.jxa'),str(src)])
        assert json.loads(b)
        dest=raw('pages-'+year+'.json')
        if dest.exists():assert dest.read_bytes()==b
        else:
            t=dest.with_suffix('.tmp');t.write_bytes(b);t.replace(dest)
if __name__=='__main__':
    for cmd in sys.argv[1:]:{'reports':reports,'hydro':hydro,'pages':pages}[cmd]()
