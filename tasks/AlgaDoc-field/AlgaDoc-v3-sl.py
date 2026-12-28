"""EAWAG Datalakes. Retrieve only the ARSO Secchi/chlorophyll and nutrient datasets."""
from pathlib import Path
import runpy,json,csv,hashlib
R=Path(__file__).resolve().parent
V=runpy.run_path(str(R/'AlgaDoc-v3-fetch.py'));G=runpy.run_path(str(R/'AlgaDoc-geo.py'))
def sources():
    return {r['id']:r for r in V['earlier']('swiss-datasets.json')if r['licenses_id']==10 and r['embargo']==0 and 'Secchi Depth, Chlorophyll and Nutrients' in r['title']}
def xy(r):return float(r['longitude']),float(r['latitude'])
def download():
    src=sources();assert set(src)=={1457,1461,1463,1465,1467,1469}
    pts=[xy(r)for r in src.values()]
    k,u=G['geometry_key'](pts,'v3sl')
    p=V['F']['get'](k,u,2_000_000)
    sh=G['Shore'](json.loads(p.read_bytes())['features'])
    for i,obj in sorted(src.items()):
        k='v3-si-'+str(i)+'.json'
        p=V['get'](k,'https://api.datalakes-eawag.ch/files?datasets_id='+str(i),500000)
        items=json.loads(p.read_bytes())
        print(i,sh.locate(xy(obj),25),len(items),str(items[0])[:260],flush=True)
        for r in items:
            if r['filetype']=='json' and (r.get('maxdatetime')or'')[:4]>='2023' and len(items)<=15:
                f=V['get']('v3-si-'+str(i)+'-'+str(r['id'])+'.csv','https://api.datalakes-eawag.ch/download/csv/'+str(r['id']),2_000_000)
                print(f.name,f.stat().st_size,f.open('rb').read(94),flush=True)
if __name__=='__main__':download()
