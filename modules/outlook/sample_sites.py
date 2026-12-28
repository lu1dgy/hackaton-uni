"""Add independently verified small-lake polygons to the refresh queue."""
from .forecast import read,DATA,CACHE
from .field import save
from .field_import import RAW
from .footprints import build_samples
from .thermal import tiles
from .optical_series import digest
from .spatial import grid
from collections import defaultdict
import hashlib,json,zipfile
import shapely
import numpy as np

def run():
    original=read('interior')
    mapping=defaultdict(set)
    with zipfile.ZipFile(DATA/'AlgaDoc-field-samples.zip')as z:
        for key in z.namelist():
            if key in original:continue
            record=json.loads(z.read(key))[0]
            file=record['geometry_file']
            assert file and '/' not in file and '..' not in file
            path=CACHE/'environment'/file if file.startswith('geo-ars-') else RAW/('AlgaDoc-'+file)
            if file=='tw-geo.json':
                # Only the HydroLAKES rings define the pixel grid. Station positions are approximate.
                path=RAW.parent/'AlgaDoc-recent'/('AlgaDoc-'+file)
                checks=[json.loads(row) for row in (path.parent/'AlgaDoc-transfer.jsonl').read_text().splitlines()]
                assert any(v.get('key')==file and v.get('sha256')==hashlib.sha256(path.read_bytes()).hexdigest() for v in checks)
            mapping[path].add(key)
    for key in read('optical-sites'):
        if key in original:continue
        geom=read('optical-history')[key]
        label,rel=geom['polygon'].split('/',1)
        path={'research':CACHE,'optical':CACHE.parent/'parallel/AlgaDoc-optical'}[label]
        source=(path/rel).resolve()
        assert source.is_relative_to(path.resolve())
        mapping[source].add(key)
    dest=CACHE/'field-points'
    dest.mkdir(exist_ok=True)
    extra={}
    for path,ids in mapping.items():
        data=json.loads(path.read_bytes())
        assert not data.get('exceededTransferLimit')
        for feature in data.get('features',[data]):
            key=str(feature['attributes']['Hylak_id'])
            if key not in ids or key in extra:continue
            rings=feature['geometry']['rings']
            checksum=digest(json.dumps(rings,separators=(',',':')).encode())
            p=dest/(key+'_'+checksum[:12]+'.json')
            if not p.exists():
                points=build_samples(rings)
                # XOR all rings for the final rounded sample locations.
                if points and points[-1]:
                    x,y=np.array(points[-1]).T
                    valid=np.zeros(len(x),bool)
                    for r in rings:
                        shape=shapely.Polygon(r)
                        if not shape.is_valid:shape=shape.buffer(0)
                        valid^=shapely.contains_xy(shape,x,y)
                    if not valid.all():continue
                p.write_text(json.dumps(points,separators=(',',':')))
            extra[key]=json.loads(p.read_text())
    print('Geometry',len(extra),'OLCI interior',sum(1 for a in extra.values()if a and len(a[-1])>=3),'Aqua grid',len({k for v in tiles(extra).values()for k,p in v.items()if len(p)>=3}))
    save('station-interior',extra)
if __name__=='__main__':run()
