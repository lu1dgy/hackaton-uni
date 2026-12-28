"""AlgaDoc • Spatial intersections of the ESA mask with fixed HydroLAKES shorelines."""
import sys,runpy,json,gzip,hashlib
from pathlib import Path
import numpy as np
import h5py, shapely
from collections import defaultdict
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT))
from modules.outlook.archive import DATA,CACHE,iso,load
from modules.outlook.forecast import read,archive
reader=runpy.run_path(str(HERE/'AlgaDoc-retrieve.py'))
STORE=reader['CACHE']
CHL_TILES=set(reader['CHL_TILES'])
QA_TILES=set(reader['QA_TILES'])

def stencil():
    """Include complete mask footprints only, with no extrapolation across tile edges."""
    blocks=defaultdict(list)
    outside=set()
    assert reader['sha']((STORE/'mask.nc').read_bytes())==reader['MASK_SHA256']
    with h5py.File(STORE/'mask.nc') as m:
        cells=m['CCI_lakeid']
        assert cells.shape==(21600,43200) and cells.chunks==(360,360)
        assert m.attrs['product_version'].decode()=='1.0'
        assert 'LAKE mask v2' in m.attrs['title'].decode()
        lat=m['lat'][:].astype(float)
        lon=m['lon'][:].astype(float)
        assert np.max(np.abs(lat-(np.arange(21600)+.5)/120+90))<1e-5
        assert np.max(np.abs(lon-(np.arange(43200)+.5)/120+180))<1e-5
        for j in range(cells.id.get_num_chunks()):
            y,x=cells.id.get_chunk_info(j).chunk_offset
            data=cells[y:y+360,x:x+360]
            iy,ix=np.where(data>0)
            target=data[iy,ix]
            if (y//1440,x//2880) not in CHL_TILES:
                outside.update(np.unique(target))
                continue
            iy=iy+y
            ix=ix+x
            ok=np.zeros(len(iy),dtype=bool)
            for a,b in QA_TILES:
                ok |= ((iy//1964)==a)&((ix//3928)==b)
            outside.update(np.unique(target[~ok]))
            for c in np.unique(target[ok]):
                keep=target==c
                blocks[int(c)].append(np.column_stack([iy[keep],ix[keep]]))
        pixels={k:np.concatenate(v) for k,v in blocks.items() if k not in outside}
    return lat,lon,pixels

def crosswalk():
    # The mask label "v2" is literal. CEDA includes this mask in its v3 catalogue.
    lat,lon,pixels=stencil()
    lakes=read('lakes')
    name=read('names')
    ids=sorted(pixels)
    bounds=np.array([[min(lon[v[:,1]]),min(lat[v[:,0]]),max(lon[v[:,1]]),max(lat[v[:,0]])]
                     for v in [pixels[c] for c in ids]])
    tree=shapely.STRtree(shapely.box(*bounds.T))
    matches=defaultdict(dict)
    used=set()
    for file in sorted((CACHE/'shore').glob('*.gz')):
        bundle=json.loads(gzip.decompress(file.read_bytes()))
        assert bundle.get('spatialReference',{}).get('wkid')==4326
        for feature in bundle['features']:
            h=str(feature['attributes']['Hylak_id'])
            if h not in lakes or h in used:
                continue
            used.add(h)
            rings=feature['geometry']['rings']
            if not rings:
                continue
            coords=np.concatenate(rings)
            if np.ptp(coords[:,0])>120:
                continue
            indices=tree.query(shapely.box(*coords.min(axis=0),*coords.max(axis=0)))
            if len(indices)==0:
                continue
            polygons=[]
            for r in rings:
                if len(r)<4:
                    continue
                polygon=shapely.Polygon(r)
                if not polygon.is_valid:
                    polygon=polygon.buffer(0)
                if polygon.is_empty:
                    continue
                shapely.prepare(polygon)
                polygons.append(polygon)
            for j in indices:
                c=ids[j]
                rows=pixels[c]
                y=lat[rows[:,0]]
                x=lon[rows[:,1]]
                good=np.zeros(len(rows),dtype=bool)
                for g in polygons:
                    w,s,e,n=g.bounds
                    test=(x>=w)&(x<=e)&(y>=s)&(y<=n)
                    if test.any():
                        good[test]^=shapely.contains_xy(g,x[test],y[test])
                if good.any():
                    matches[h][c]=(rows[good],file)
    claimed=defaultdict(set)
    for h,parts in matches.items():
        for c,(rows,_) in parts.items():
            if len(rows)/len(pixels[c])>=.1:
                claimed[c].add(h)
    accepted={}
    rejected=[]
    for h,parts in sorted(matches.items(),key=lambda p:int(p[0])):
        c=max(parts,key=lambda c:len(parts[c][0]))
        rows,file=parts[c]
        fraction=len(rows)/len(pixels[c])
        dominance=len(rows)/sum(len(item[0]) for item in parts.values())
        reasons=[]
        if fraction<.90: reasons.append('CCI overlap under 90%')
        if dominance<.95: reasons.append('secondary CCI id over 5%')
        if len(claimed[c])!=1: reasons.append('ambiguous CCI id')
        if len(rows)<10: reasons.append('fewer than 10 intersected cells')
        if h not in archive().NameToInfo: reasons.append('no AlgaDoc v2.1 history')
        details=dict(hydro_id=h,cci_id=c,name=(name.get(h)or[''])[0],country=lakes[h][2],
                     n_cci=len(pixels[c]),n_inside=len(rows),overlap=round(fraction,5),dominance=round(dominance,5),
                     min_lat=round(float(min(lat[rows[:,0]])),6),max_lat=round(float(max(lat[rows[:,0]])),6),
                     min_lon=round(float(min(lon[rows[:,1]])),6),max_lon=round(float(max(lon[rows[:,1]])),6),
                     grid_sha256=hashlib.sha256(rows.astype('<i4').tobytes()).hexdigest(),
                     geometry=file.name,reason=' | '.join(reasons))
        if reasons:
            rejected.append(details)
        else:
            accepted[h]=(details,rows)
    assert len({d['cci_id'] for d,v in accepted.values()})==len(accepted)
    if not accepted:
        raise ValueError('No AlgaDoc matches. Verify HydroLAKES shore geometries and archived lake IDs.')
    return accepted,rejected
