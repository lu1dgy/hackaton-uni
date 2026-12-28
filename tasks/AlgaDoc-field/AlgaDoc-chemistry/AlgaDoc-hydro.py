"""Public HydroLAKES point intersections for the GFQA stations. Full original rings."""
import csv,gzip,json,runpy,sys
from urllib.parse import urlencode
from pathlib import Path
from hashlib import sha256
A=runpy.run_path(str(Path(__file__).with_name('AlgaDoc-input.py')))
raw,get=A['raw'],A['get']
base='https://services5.arcgis.com/caWDr9qv9f34KIAZ/arcgis/rest/services/HydroLAKES_Polygons/FeatureServer/0/query'
def batches():
 st=A['links']()
 ids=set()
 for p in sorted(A['C'].glob('AlgaDoc-*.csv.gz')):
    if not p.name.startswith(('AlgaDoc-GFQA-','AlgaDoc-missing-')):continue
    with gzip.open(p,'rt')as f:
        for r in csv.reader(f):
            if r[10] in ('Good','Fair'):ids.add(r[1])
 ids=sorted(ids,key=lambda k:(st[k][2]!='Reservoir station',st[k][1]!='Uruguay',st[k][1],st[k][5],st[k][6],k))
 for i in range(0,len(ids),37):
    names=ids[i:i+37]
    pts=[st[k][5:7]for k in names]
    q=dict(geometry=json.dumps({'points':pts},separators=(',',':')),geometryType='esriGeometryMultipoint',spatialRel='esriSpatialRelIntersects',inSR=4326,f='json',outSR=4326,outFields='Hylak_id,Lake_name,Country,Lake_area',returnGeometry='true')
    url=base+'?'+urlencode(q)
    yield names,'gf-'+sha256(url.encode()).hexdigest()[:10]+'.json',url
def fetch():
 for i,(names,k,u) in enumerate(batches()):
    try:
        p=get(k,u,3_500_000);x=json.loads(p.read_bytes())
        assert not x.get('exceededTransferLimit')and 'features'in x
        print(i,len(names),len(x['features']),p.stat().st_size,flush=True)
    except Exception as e:print('missing',i,str(e)[:85],flush=True)
if __name__=='__main__':fetch()
