"""Fetch official lake names and areas by identifier only."""
import json,time
from .sources import DATA,CACHE
from .spatial import HYDRO,get
def fetch():
    meta=json.loads((DATA/'AlgaDoc-lakes.json').read_text())
    f=CACHE/'names.json'
    names=json.loads(f.read_text()) if f.exists() else {}
    ids=[i for i in meta if i not in names]
    for j in range(0,len(ids),120):
        group=ids[j:j+120]
        r=get(HYDRO,where='Hylak_id IN ('+','.join(group)+')',outFields='Hylak_id,Lake_name,Country,Lake_area,Depth_avg',returnGeometry='false',f='json')
        if 'features' not in r:raise ValueError(str(r)[:150])
        for row in r['features']:
            a=row['attributes']
            i=str(a['Hylak_id'])
            if i in group:names[i]=[a[k] for k in ('Lake_name','Country','Lake_area','Depth_avg')]
        print(len(names))
        f.write_text(json.dumps(names,ensure_ascii=False))
        time.sleep(.6)
    (DATA/'AlgaDoc-names.json').write_text(json.dumps(names,ensure_ascii=False,separators=(',',':')))
if __name__=='__main__':fetch()
