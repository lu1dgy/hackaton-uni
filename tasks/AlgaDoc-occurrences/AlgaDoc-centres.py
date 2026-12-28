"""Derive lake display positions from HydroLAKES polygon geometry, never from observation coordinates."""
import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path
import runpy
from urllib.parse import urlencode
from zipfile import ZipFile
import shapely

HERE=Path(__file__).resolve().parent
REQ=runpy.run_path(str(HERE/'AlgaDoc-requests.py'))
GEO=runpy.run_path(str(HERE/'AlgaDoc-geometry.py'))
CACHE=REQ['CACHE']
IDS=set('12563 1284465 12875 12894 1289984 1290490 1290500 1291647 1291797 1297010 151160 157504 157525 157727 157761 157859 158103 158706 158794 180767'.split())
SITE='https://ws.geonorge.no/stedsnavn/v1/punkt?'
VERS='https://rajapinnat.ymparisto.fi/api/vesla/2.0/odata/Site_Wide?$filter=Site_Id%20eq%201894%20or%20Site_Id%20eq%204881&$select=Site_Id,Name,LakeCode,Lake,CoordEUREFFIN_WGS84_Lat,CoordEUREFFIN_WGS84_Long'


def shapes(field):
    polygons={}
    with ZipFile(HERE/'AlgaDoc-evidence.zip') as z:
        refs=json.loads(z.read('AlgaDoc-manifest.json'))['polygons']
        for country,coord,attr,status,key in json.loads(z.read('AlgaDoc-points.json')):
            if not attr or str(attr['Hylak_id']) not in IDS:
                continue
            lake=str(attr['Hylak_id'])
            if lake in polygons:
                if not polygons[lake][0].contains(shapely.Point(coord)):
                    raise ValueError('Multiple incompatible geometries')
                continue
            raw=(field/Path(key).name).read_bytes() if key.startswith('AlgaDoc-field/') else z.read(key)
            if hashlib.sha256(raw).hexdigest()!=refs[key]['sha256']:raise ValueError(key)
            ix=GEO['parse'](raw)
            if lake in ix[3] or status!='interior':raise ValueError('Invalid source geometry')
            surface=shapely.Polygon()
            for shape,h in zip(ix[1],ix[2]):
                if h==lake:surface=surface.symmetric_difference(shape)
            if not surface.is_valid or not surface.contains(shapely.Point(coord)):
                raise ValueError('Invalid water polygon')
            c=surface.centroid
            method='centroid'
            if not surface.contains(c):
                c=surface.representative_point()
                method='point_on_surface'
            pt=shapely.Point(round(c.x,7),round(c.y,7))
            if not surface.contains(pt) or tuple(pt.coords)[0]==tuple(coord):
                raise ValueError(lake)
            data=dict(country=attr['Country'],lat=pt.y,lon=pt.x,point_type=method,
                      source='HydroLAKES',geometry_id=lake,area_km2=attr['Lake_area'],
                      name=(attr.get('Lake_name') or '').strip() or None,name_source=None)
            polygons[lake]=(surface,data)
    if polygons.keys()!=IDS:raise ValueError(IDS-polygons.keys())
    return polygons


def location_url(geom,r):
    x,y=r['lon'],r['lat']
    x1,y1,x2,y2=geom.bounds
    span=math.hypot(max(abs(x-x1),abs(x-x2))*math.cos(math.radians(y)),max(abs(y-y1),abs(y-y2)))
    radius=min(5000,max(700,math.ceil(112000*span)))
    return SITE+urlencode(dict(nord=y,ost=x,koordsys=4326,utkoordsys=4326,radius=radius,treffPerSide=500))


def places(d):
    return dict(metadata=d['metadata'],places=[r for r in d['navn'] if r['navneobjekttype'] in
        {'Vann','Innsjø','Tjern','Vatn','Regulert vann','Regulert innsjø','Magasin'}])


def lookup(surface,name):
    keep=[]
    for entry in name['places']:
        pt=entry['representasjonspunkt']
        if pt['koordsys']!=4326 or not surface.contains(shapely.Point(pt['øst'],pt['nord'])):
            continue
        if entry['stedstatus']!='aktiv': continue
        keep.append(entry)
    return keep


NAMES=HERE/'AlgaDoc-lake-names.json.gz'
OUT=HERE/'AlgaDoc-centres.json'


def names(geoms,online=False):
    """Preserve only water-feature names and the two Finnish lake registry records."""
    if not online:return json.loads(gzip.decompress(NAMES.read_bytes()))
    result={'FI':dict(url=VERS,values=json.loads(REQ['get']('fi-lakenames.json',VERS))['value']),'NO':{}}
    for lake,(surface,r) in geoms.items():
        if r['country']!='Norway':continue
        prefix=location_url(surface,r)
        hits=[]; urls=[]
        for side in range(1,11):
            url=prefix+(f'&side={side}' if side>1 else '')
            filename='no-lake-'+lake+(f'-page{side}' if side>1 else '')+'.json'
            data=json.loads(REQ['get'](filename,url,5_000_000,fields=places))
            urls.append(url)
            hits.extend(lookup(surface,data))
            if data['metadata']['totaltAntallTreff']<=side*500:
                break
        else:
            raise ValueError('More than 5000 candidate placenames')
        result['NO'][lake]=dict(urls=urls,values=hits)
    NAMES.write_bytes(gzip.compress(json.dumps(result,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode(),mtime=0))
    return result


def norwegian(surface,entry):
    candidates=lookup(surface,{'places':entry['values']})
    labels={}
    for row in candidates:
        if row['navneobjekttype'] not in ('Vann','Innsjø','Tjern','Vatn','Regulert vann','Regulert innsjø','Magasin'):
            raise ValueError('Not a lake name')
        options=[obj for obj in row['stedsnavn'] if obj['navnestatus']=='hovednavn' and
                 obj['skrivemåtestatus'].startswith(('godkjent','vedtatt'))]
        preferred=[k for k in options if 'prioritert' in k['skrivemåtestatus']] or options
        if len(preferred)>1:raise ValueError('Conflicting primary spellings')
        if preferred:
            labels.setdefault(preferred[0]['skrivemåte'],[]).append(row['stedsnummer'])
    if not labels:raise ValueError('No official primary lake name')
    return labels


def build(field,online):
    geoms=shapes(field)
    data=names(geoms,online)
    records=json.loads(gzip.decompress((HERE/'AlgaDoc-occurrences.json.gz').read_bytes()))['lakes']
    output={}
    for lake,(surface,record) in geoms.items():
        if lake not in records:raise ValueError('Missing dated observation')
        x,y=record['lon'],record['lat']
        point=shapely.Point(x,y)
        if record['point_type']=='centroid':
            from shapely.affinity import scale
            distance=scale(surface.boundary,xfact=110000*math.cos(math.radians(y)),yfact=110000,origin=point).distance(point)
            if distance<15:
                c=surface.representative_point()
                point=shapely.Point(round(c.x,7),round(c.y,7))
                record.update(lat=point.y,lon=point.x,point_type='point_on_surface',point_note='centroid_near_shore')
        if not surface.contains(point):raise ValueError('Outside lake polygon')
        record.update(coordinate_role='map_only',crs='EPSG:4326',source_url='https://www.hydrosheds.org/products/hydrolakes',
                      license='https://creativecommons.org/licenses/by/4.0/')
        if record['country']=='Finland':
            hits=[r for r in data['FI']['values'] if str(r['Site_Id']) in {a['station'] for a in records[lake]}
                  and surface.contains(shapely.Point(float(r['CoordEUREFFIN_WGS84_Long']),float(r['CoordEUREFFIN_WGS84_Lat'])))]
            selected,=hits
            record.update(name=selected['Lake'],name_source='Syke · VESLA',name_ids=[selected['LakeCode']],
                          name_url=data['FI']['url'])
        elif record['country']=='Norway':
            labels=norwegian(surface,data['NO'][lake])
            if len(labels)>1 and lake!='157727':raise ValueError('Ambiguous name')
            record.update(name=' / '.join(sorted(labels)),name_source='Kartverket · SSR',
                          name_ids=sorted({k for group in labels.values() for k in group}),
                          name_url='https://ws.geonorge.no/stedsnavn/v1/')
            if len(labels)>1:
                record.update(name_type='composite',name_note='Two distinct named waters in one HydroLAKES polygon.')
        elif lake=='180767' and record['country']=='Uganda':
            ids={v['id'] for v in records[lake] if v['source']=='UG'}
            with ZipFile(HERE/'AlgaDoc-evidence.zip') as z:
                rows=[row for f in z.namelist() if f.startswith('AlgaDoc-gb-ug-')
                      for row in json.loads(z.read(f))['results'] if str(row['key']) in ids]
            if not rows or {str(row['key']) for row in rows}!=ids or any(
                not surface.contains(shapely.Point(row['decimalLongitude'],row['decimalLatitude'])) for row in rows
            ):raise ValueError('Ugandan survey position')
            label,={row['waterBody'] for row in rows}
            record.update(name=label,name_source='NaFIRRI · 2026 survey',name_ids=sorted(ids),
                          name_url='https://doi.org/10.15468/bzeace')
        else:raise ValueError(lake)
        if not record['name']:raise ValueError(lake)
        output[lake]=record
    return output


if __name__=='__main__':
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument('--field',type=Path,default=CACHE.parent/'AlgaDoc-field')
    args.add_argument('--build',action='store_true',help='Generate from cached public place-name and polygon responses')
    settings=args.parse_args()
    data=build(settings.field,settings.build)
    if settings.build:
        OUT.write_text(json.dumps(data,ensure_ascii=False,sort_keys=True,indent=1)+'\n')
    elif data!=json.loads(OUT.read_bytes()):
        raise ValueError('Map points do not match source geometries')
    print('AlgaDoc water body map positions',len(data))
