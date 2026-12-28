from pathlib import Path
from collections import Counter,defaultdict
import runpy,zipfile,xml.etree.ElementTree as ET,csv,json,shapely,math
ROOT=Path(__file__).resolve().parent
A=runpy.run_path(str(ROOT/'AlgaDoc-fetch.py'));raw=A['raw']
def load():
    z=zipfile.ZipFile(raw('tw-history-full.ods'))
    rows=[[''.join(e.itertext()) for e in row]for row in ET.fromstring(z.read('content.xml')).findall('.//{*}table-row')]
    return rows
def sites():
    r=list(csv.DictReader(raw('tw-sites.csv').open(encoding='utf-8-sig')))
    q=json.loads(raw('tw-geo.json').read_bytes())
    assert q['spatialReference']['wkid']==4326 and not q.get('exceededTransferLimit') and len(q['features'])==270
    geo={str(f['attributes']['Hylak_id']):[shapely.Polygon(g)for g in f['geometry']['rings']] for f in q['features']}
    out={}
    for x in r:
        if not x["twd97lon"] or not x["twd97lat"]:continue
        xy=float(x['twd97lon']),float(x['twd97lat'])
        p=shapely.Point(*xy)
        hits=[h for h,a in geo.items() if sum(t.contains(p)for t in a)%2 and not any(t.touches(p) for t in a)]
        margin=min((g.boundary.distance(p)*100000 for h in hits for g in geo[h]),default=0)
        assert x['siteid'] not in out and len(hits)<=1 and 118.12<xy[0]<122.2 and 21.7<xy[1]<26.5
        out[x['siteid']]=(x,hits,margin)
    return out
