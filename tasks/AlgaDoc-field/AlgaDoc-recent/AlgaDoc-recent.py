from pathlib import Path
from urllib.parse import urlencode,urljoin
import runpy,sys,html,re,json
F=runpy.run_path(str(Path(__file__).with_name('AlgaDoc-fetch.py')))
raw,get=F['raw'],F['get']
tw='https://data.moenv.gov.tw'
def complete():
 g='https://services5.arcgis.com/caWDr9qv9f34KIAZ/arcgis/rest/services/HydroLAKES_Polygons/FeatureServer/0/query'
 q=dict(geometry='118.12,21.7,122.2,26.5',geometryType='esriGeometryEnvelope',inSR=4326,spatialRel='esriSpatialRelIntersects',where='1=1',outFields='Hylak_id,Lake_name,Country,Lake_area',returnGeometry='true',outSR=4326,f='json')
 for k,u in [('tw-sites.html','https://data.gov.tw/dataset/6395'),('tw03-gov.html','https://data.gov.tw/dataset/6345'),('tw-geo.json',g+'?'+urlencode(q)),('tw-declare.html','https://www.moenv.gov.tw/announcement/publicdeclare/913.html'),('tw-license-en.html','https://data.gov.tw/en/license')]:
    p=get(k,u)
    print(k,p.stat().st_size,flush=True)
