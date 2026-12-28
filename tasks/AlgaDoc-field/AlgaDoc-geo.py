"""Retrieve full WGS84 HydroLAKES geometries at station coordinates."""
from urllib.parse import urlencode
from pathlib import Path
import json,runpy,math,hashlib
import shapely
F=runpy.run_path(str(Path(__file__).with_name('AlgaDoc-fetch.py')))
HYDRO='https://services5.arcgis.com/caWDr9qv9f34KIAZ/arcgis/rest/services/HydroLAKES_Polygons/FeatureServer/0/query'
def geometry_key(points,key):
    points=sorted(set((round(x,8),round(y,8)) for x,y in points))
    q=dict(geometry=json.dumps({'points':points},separators=(',',':')),geometryType='esriGeometryMultipoint',spatialRel='esriSpatialRelIntersects',inSR=4326,f='json',outSR=4326,outFields='Hylak_id,Lake_name,Country,Lake_area',returnGeometry='true')
    u=HYDRO+'?'+urlencode(q)
    key='geo-'+key+'-'+hashlib.sha256(u.encode()).hexdigest()[:12]+'.json'
    return key,u
def geometry(points,key):
    key,u=geometry_key(points,key)
    p=F['get'](key,u,60_000_000)
    obj=json.loads(p.read_bytes())
    if 'features' not in obj or obj.get('exceededTransferLimit') or (obj['features'] and obj.get('spatialReference',{}).get('wkid')!=4326):raise ValueError(str(obj)[:250])
    return key,obj['features']
def italian():
    import csv
    from rasterio.warp import transform
    with (F['C']/'AlgaDoc-it2.csv').open(encoding='utf-8-sig') as f:
        rows=list(csv.reader(f))[1:]
    sites={}
    for r in rows:
        if int(r[0])<2023:continue
        xy=tuple(round(a[0],8) for a in transform('EPSG:3003','EPSG:4326',[float(r[6])],[float(r[7])]))
        assert sites.setdefault((r[5],r[2]),xy)==xy
    return sites
if __name__=='__main__':
    k,geo=geometry(italian().values(),'it')
    print(k,[f['attributes'] for f in geo])

class Shore:
    """Strict even-odd membership, no snapping. Quarantine invalid rings and near-shore points."""
    def __init__(self,features):
        self.rings=[]
        self.ids=[]
        self.invalid=set()
        self.reconstructed=[]
        for row in features:
            i=str(row['attributes']['Hylak_id'])
            for ring in row['geometry']['rings']:
                if len(ring)<4 or ring[0]!=ring[-1]:raise ValueError('Open ring')
                poly=shapely.Polygon(ring)
                # A ring touching itself at a repeated vertex can encode a hole or
                # a disjoint part. Only accept decomposition if the entire original
                # boundary is preserved and the signed area agrees. Never buffer.
                if (not poly.is_valid and shapely.is_valid_reason(poly).startswith('Ring Self-intersection')
                    and len(set(map(tuple,ring)))<len(ring)-1):
                    fixed=shapely.make_valid(poly)
                    if (fixed.is_valid and fixed.geom_type in ('Polygon','MultiPolygon')
                        and math.isclose(poly.area,fixed.area,rel_tol=1e-10,abs_tol=1e-15)
                        and poly.boundary.equals(fixed.boundary)):
                        self.reconstructed.append(i)
                        poly=fixed
                if not poly.is_valid or poly.bounds[2]-poly.bounds[0]>180:
                    self.invalid.add(i)
                shapely.prepare(poly)
                self.ids.append(i)
                self.rings.append(poly)
        self.tree=shapely.STRtree(self.rings)
    def locate(self,xy,min_m=15):
        from collections import Counter
        x,y=xy
        if not (-180<=x<=180 and -89<y<89):return '', 'invalid_coordinate'
        point=shapely.Point(x,y)
        hits=Counter()
        near=set()
        # Lower bound conversion from degrees over a station-sized window (up to 2 km).
        if not 0<=min_m<=2000:return '', 'invalid_radius'
        dx=110000*math.cos(math.radians(abs(y)+.03))
        half=min_m/dx
        for j in self.tree.query(shapely.box(x-half,y-half,x+half,y+half)):
            i,p=self.ids[j],self.rings[j]
            if p.intersects(point):
                if i in self.invalid:return '', 'invalid_geometry'
                if not p.contains(point):return '', 'boundary'
                hits[i]+=1
            # Only evaluate local ring boundaries; islands and disjoint parts included.
            if p.boundary.distance(point)<half:
                from shapely.affinity import scale
                if scale(p.boundary,xfact=dx,yfact=110000,origin=xy).distance(point)<min_m:
                    near.add(i)
        chosen=[i for i,n in hits.items() if n%2]
        if len(chosen)>1:return '', 'ambiguous'
        if not chosen:return '', 'island' if hits else 'no_polygon'
        if chosen[0] in near:return '', 'shore_uncertain'
        return chosen[0],'within'
