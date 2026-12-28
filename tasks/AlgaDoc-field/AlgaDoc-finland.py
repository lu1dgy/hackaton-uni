"""Batch authoritative multi-point queries. No simplification and no patching the input polygons."""
import json,math,runpy,time,sys
from pathlib import Path
G=runpy.run_path(str(Path(__file__).with_name('AlgaDoc-geo.py')))
C=G['F']['C']
def pages(read):
    for ix in range(60):
        name='fi-chl-%03d.json'%ix
        d=json.loads(read(name))
        for r in d['value']:yield name,r
        if 'odata.nextLink' not in d: return
    raise ValueError('incomplete data')
def point(r):
    return tuple(float(r['Site_Wide']['CoordEUREFFIN_WGS84_'+k]) for k in ['Long','Lat'])
def groups(rows):
    # Cluster geographically, limiting the URI to under 1,900 characters.
    points=sorted(set(point(x) for _,x in rows if x['Flag']==None and x['Value']>0),key=lambda p:(int(p[1]*3),int(p[0]*2),p))
    for ix in range(0,len(points),42):yield points[ix:ix+42]
def batch():
    rows=list(pages(lambda k:(C/('AlgaDoc-'+k)).read_bytes()))
    print('results',len(rows))
    for ix,points in enumerate(groups(rows)):
        key,u=G['geometry_key'](points,'fi')
        assert len(u)<1950
        if (C/('AlgaDoc-'+key)).exists():continue
        try:
            _,features=G['geometry'](points,'fi')
            print(ix,len(points),len(features),(C/('AlgaDoc-'+key)).stat().st_size,flush=True)
        except Exception as e:
            print('error',ix,str(e)[:80],flush=True)
            if 'budget' in str(e):break
            time.sleep(3)
if __name__=='__main__':batch()

def sdt_pages(read):
    for ix in range(100):
        name='fi-sdt-%03d.json'%ix
        d=json.loads(read(name))
        for r in d['value']:yield name,r
        if 'odata.nextLink' not in d:return
    raise ValueError('incomplete data')

def extra_sdt(rows,known):
    more=sorted({point(r) for _,r in rows if float(r['Value'])>0}-set(known),key=lambda p:(int(p[1]*3),int(p[0]*2),p))
    for ix in range(0,len(more),42):yield more[ix:ix+42]

def secchi_geometry():
    read=lambda k:(C/('AlgaDoc-'+k)).read_bytes()
    chl_points={p for pts in groups(list(pages(read))) for p in pts}
    raw=list(sdt_pages(read))
    for ix,pts in enumerate(extra_sdt(raw,chl_points)):
        name,fs=G['geometry'](pts,'sdt')
        print(ix,len(pts),len(fs),flush=True)
