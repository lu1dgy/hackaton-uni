import runpy,collections,json,sys
from pathlib import Path
from urllib.parse import urlencode
R=Path(__file__).resolve().parent
A=runpy.run_path(str(R/'AlgaDoc-rings.py'))
G=A['G'];F=A['F'];I=A['I']
def search(date,rows):
    x=[float(r['lon']) for r in rows];y=[float(r['lat'])for r in rows]
    bbox=','.join(map(str,(min(x)-.01,min(y)-.01,max(x)+.01,max(y)+.01)))
    u='https://planetarycomputer.microsoft.com/api/stac/v1/search?'+urlencode(dict(collections='sentinel-3-olci-wfr-l2-netcdf',bbox=bbox,datetime=date+'T00:00:00Z/'+date+'T23:59:59Z',limit=20))
    p=F['get']('v2-stac-'+date+'-'+rows[0]['country']+'.json',u)
    obj=json.loads(p.read_bytes()); assert not any(x.get('rel')=='next' for x in obj['links'])
    return obj['features']
def groups():
    d=collections.defaultdict(list)
    for r in I['read']('field.csv.gz'):
        if r['country']=='China' and r['metric']=='chlorophyll':d[r['date']].append(r)
    return d
if __name__=='__main__':
    for d,rows in sorted(groups().items(),key=lambda p:-len(p[1])):
        result=search(d,rows)
        print(d,len(rows),[(x['id'],x['properties'].get('eo:cloud_cover')) for x in result],flush=True)
