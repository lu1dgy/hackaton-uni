"""AlgaDoc. Exact polygon queries for reported monitoring stations. Never snap to a nearby lake."""
import collections
import hashlib
import json
import math
from pathlib import Path
import runpy
from urllib.parse import urlencode, parse_qs, urlsplit
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
REQ = runpy.run_path(str(HERE/'AlgaDoc-requests.py'))
CACHE = REQ['CACHE']
HYDRO = 'https://services5.arcgis.com/caWDr9qv9f34KIAZ/arcgis/rest/services/HydroLAKES_Polygons/FeatureServer/0/query?'


def reuse(field):
    saved=HERE/'AlgaDoc-evidence.zip'
    if saved.exists():
        with ZipFile(saved) as z:
            refs=json.loads(z.read('AlgaDoc-manifest.json'))['polygons']
        for name,entry in sorted(refs.items()):
            if name.startswith('AlgaDoc-field/'):
                yield dict(key=Path(name).name.removeprefix('AlgaDoc-'),**entry)
    elif (field/'AlgaDoc-transfer.jsonl').is_file():
        for line in (field/'AlgaDoc-transfer.jsonl').read_text().splitlines():
            yield json.loads(line)


def query(points):
    params = dict(geometry=json.dumps({'points':sorted(points)},separators=(',',':')),
                  geometryType='esriGeometryMultipoint',spatialRel='esriSpatialRelIntersects',
                  inSR=4326,f='json',outSR=4326,outFields='Hylak_id,Lake_name,Country,Lake_area',
                  returnGeometry='true')
    return HYDRO+urlencode(params)


def batches(points, country):
    """Reuse existing public full-coordinate responses only for the identical query points."""
    pending=set(points)
    if country=='FI':
        field = CACHE.parent/'AlgaDoc-field'
        for r in reuse(field):
            if not r.get('sha256') or not r['key'].startswith(('geo-fi-', 'geo-sdt-')):
                continue
            raw_points=json.loads(parse_qs(urlsplit(r['url']).query)['geometry'][0])['points']
            target=pending.intersection(map(tuple,raw_points))
            if not target:
                continue
            if query(raw_points)!=r['url']:
                raise ValueError('Changed geometry query')
            path = field/('AlgaDoc-'+r['key'])
            if hashlib.sha256(path.read_bytes()).hexdigest()!=r['sha256']:
                raise ValueError('Geometry cache mismatch')
            yield target, path, r['url']
            pending.difference_update(target)
    remainder=sorted(pending,key=lambda xy:(int(xy[1]),xy[0],xy[1]))
    for k in range(0,len(remainder),36):
        target=remainder[k:k+36]
        url=query(target)
        name='geo-'+country+'-'+hashlib.sha256(url.encode()).hexdigest()[:16]+'.json'
        yield target,CACHE/('AlgaDoc-'+name),url


def download(points,country):
    total=0
    for target,path,url in batches(points,country):
        if path.parent==CACHE:
            data=REQ['get'](path.name.removeprefix('AlgaDoc-'),url,20_000_000)
            obj=json.loads(data)
            if 'features' not in obj or obj.get('exceededTransferLimit'):
                raise ValueError('Incomplete polygon query')
            total+=len(data)
            print(country, path.name,len(target),len(data),flush=True)
    print(country,len(points),'points, additional geometry bytes',total,flush=True)


def parse(data):
    import shapely
    obj=json.loads(data)
    if (obj.get('exceededTransferLimit') or 'features' not in obj
            or (obj['features'] and obj['spatialReference']['wkid']!=4326)):
        raise ValueError('Missing or incomplete HydroLAKES geometry')
    shapes=[]; identity=[]; invalid=set(); attributes={}
    for feature in obj['features']:
        a=feature['attributes']
        lake=str(a['Hylak_id'])
        if lake in attributes: raise ValueError('Repeated HydroLAKES ID')
        attributes[lake]=a
        for ring in feature['geometry']['rings']:
            if len(ring)<4 or ring[0]!=ring[-1]: raise ValueError('Open ring')
            poly=shapely.Polygon(ring)
            if not poly.is_valid:
                # Only repair repeated touching vertices when the full original boundary and area survive.
                fixed=shapely.make_valid(poly)
                if (fixed.geom_type in ('Polygon','MultiPolygon') and fixed.is_valid
                        and fixed.boundary.equals(poly.boundary)
                        and math.isclose(fixed.area,poly.area,rel_tol=1e-10,abs_tol=1e-15)):
                    poly=fixed
                else:
                    invalid.add(lake)
            shapes.append(poly); identity.append(lake)
    return shapely.STRtree(shapes),shapes,identity,invalid,attributes


def classify(index,xy,radius):
    from shapely import Point,box
    from shapely.affinity import scale
    tree, polys, ids, invalid, attributes = index
    x,y=xy
    if not (-180<=x<=180 and -89<y<89 and 0<radius<=2000):
        return None,'position_uncertain'
    point=Point(x,y)
    hits=collections.Counter(); close=set()
    x_factor=110000*math.cos(math.radians(abs(y)+.03))
    pad=radius/x_factor
    for j in tree.query(box(x-pad,y-pad,x+pad,y+pad)):
        ring=polys[j]; lake=ids[j]
        if ring.intersects(point):
            if lake in invalid:return None,'invalid_geometry'
            if not ring.contains(point):return None,'on_boundary'
            hits[lake]+=1
        if ring.boundary.distance(point)<=pad:
            if scale(ring.boundary,xfact=x_factor,yfact=110000,origin=xy).distance(point)<=radius:
                close.add(lake)
    interior=[i for i,n in hits.items() if n%2]
    if len(interior)!=1:return None,'multiple' if interior else 'outside'
    lake=interior[0]
    if lake in close:return None,'border_zone'
    return attributes[lake],'interior'


def assign(groups):
    resolved={}; refs={}
    for country,positions in groups.items():
        for target,path,url in batches(positions,country):
            key=path.parent.name+'/'+path.name
            data=path.read_bytes()
            refs[key]=dict(sha256=hashlib.sha256(data).hexdigest(),url=url)
            index=parse(data)
            for xy in target:
                info,status=classify(index,xy,positions[xy])
                resolved[country,xy]=(info,status,key)
    return resolved, refs
