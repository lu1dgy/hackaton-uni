"""Independent raw-ring parity and same lake/day/parameter review against UNEP GEMS/Water."""
from pathlib import Path
import gzip,csv,zipfile,io,json,sys,runpy,collections,hashlib
import numpy as np
R=Path(__file__).resolve().parent
F=runpy.run_path(str(R/'AlgaDoc-field.py'))
V=runpy.run_path(str(R/'AlgaDoc-v3-fetch.py'))
I=runpy.run_path(str(R/'AlgaDoc-v3/AlgaDoc-import.py'))
def parity(x,y,g):
    a=np.asarray(g,dtype=float)
    x0,y0=a[:-1].T;x1,y1=a[1:].T
    k=(y0>y)!=(y1>y)
    return int(np.count_nonzero(x<x0[k]+(x1[k]-x0[k])*(y-y0[k])/(y1[k]-y0[k]))%2)
def main():
    rows=list(I['read']('delta.csv.gz'));evidence=list(I['read']('event-coordinates.csv.gz'))
    pts=collections.defaultdict(set)
    for r in rows+evidence:pts[r['geometry_file']].add((float(r['lon']),float(r['lat']),r['hylak_id']))
    for file,points in pts.items():
        d=V['earlier'](file)
        assert not d.get('exceededTransferLimit')and d['spatialReference']['wkid']==4326
        rings=collections.defaultdict(list)
        for f in d['features']:
            h=str(f['attributes']['Hylak_id'])
            for ring in f['geometry']['rings']:
                a=np.asarray(ring);rings[h].append((a.min(axis=0),a.max(axis=0),a))
        for x,y,s in points:
            hits={h for h,parts in rings.items() if sum(parity(x,y,ring)for lo,hi,ring in parts if lo[0]<=x<=hi[0]and lo[1]<=y<=hi[1])%2}
            assert hits=={s}
    selected=collections.defaultdict(list)
    for r in rows:selected[r['hylak_id'],r['date'],r['metric']].append(r)
    D=F['D']
    catalog=(D/'AlgaDoc-GEMS-stations.json.gz').read_bytes()
    archive=(D/'AlgaDoc-GFQA.zip').read_bytes()
    info=json.loads(gzip.decompress(catalog))
    overlaps=collections.Counter()
    with zipfile.ZipFile(io.BytesIO(archive))as z:
        for m,metric in [('Chl-a','chlorophyll'),('TURB','turbidity'),('TRANS','secchi')]:
            with z.open(m+'.csv')as f:
                for g in csv.DictReader(io.TextIOWrapper(f)):
                    if g['date']<'2023-01-01':continue
                    h=info[g['id']][0]
                    for r in selected.get((h,g['date'],metric),[]):
                        overlaps[metric]+=1
                        if abs(float(r['lat'])-info[g['id']][6])<.01 and abs(float(r['lon'])-info[g['id']][5])<.02:
                            raise ValueError('Unresolved overlap '+r['id'])
    result=dict(additions=len(rows),event_rows=len(evidence),verified_coordinates=sum(len(p)for p in pts.values()),
        same_lake_day_parameter=overlaps,gems_zip_sha256=F['sha'](archive),gems_sites_sha256=F['sha'](catalog))
    print(result);F['save']('v3-crosscheck.json',result)
if __name__=='__main__':main()
