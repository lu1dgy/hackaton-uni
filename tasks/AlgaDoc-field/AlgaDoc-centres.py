"""Separate station-centre tier. No adjustment of coordinates. Reject competing water polygons."""
from pathlib import Path
import runpy,json,math,shapely
from collections import Counter,defaultdict
R=Path(__file__).resolve().parent
A=runpy.run_path(str(R/'AlgaDoc-rings.py'))
G=A['G'];coord=A['coord']
def extend(old,rows,ev,read,records):
    def present(r):return r['country']=='Finland' and r['spatial_status']=='shore_uncertain'
    assert json.loads(read('v2-hydro.json'))['advancedQueryCapabilities']['supportsQueryWithDistance']
    code={}
    for k in sorted(set(r['source_file']for r in rows+old if r['source_file'].startswith(('fi-sdt','fi-chl')))):
        for item in json.loads(read(k))['value']:
            station='VESLA:'+str(item['Site_Id'])
            lakecode=item['Site_Wide'].get('LakeCode') or ''
            assert code.setdefault(station,lakecode)==lakecode
    known=A['known'](rows+old,read)
    groups=defaultdict(set)
    locations={}
    for r in rows:
        if present(r):groups[r['geometry_file']].add(coord(r))
    for key,pts in groups.items():
        obj=json.loads(read(key))
        assert not obj.get('exceededTransferLimit') and obj['spatialReference']['wkid']==4326
        sh=G['Shore'](obj['features'])
        for xy in pts:
            new=sh.locate(xy,50)
            assert locations.setdefault(xy,new)==new
    by_site=defaultdict(set)
    by_code=defaultdict(set)
    for r in old+rows:
        if r['country']!='Finland':continue
        lake=r['hylak_id'] or locations.get(coord(r),('',''))[0]
        if lake and code[r['station']]:
            by_site[r['station']].add(lake)
            by_code[code[r['station']]].add(lake)
    candidate=defaultdict(set)
    query={}
    for pts,(key,url) in A['areas'](rows):
        assert records[key]['url']==url
        hs=A['ids'](read(key))
        for xy in pts:
            h=locations[xy][0];query[xy]=key
            if h:
                assert h in hs
                for other in hs-{h}:candidate[other].add(xy)
    for hs,(key,url) in A['missing'](set(candidate)-set(known)):
        assert records[key]['url']==url and A['ids'](read(key))==set(hs)
        known.update({h:key for h in hs})
    # Reject even close approaches to outer rings of competitors, including
    # points in holes and any invalid nearby competitor. 210 m >= radius+10 m.
    clash=defaultdict(set)
    bbox={}
    for x,y in query:
        dx=210/(110000*math.cos(math.radians(y+.03)));dy=210/110000
        bbox[x,y]=shapely.box(x-dx,y-dy,x+dx,y+dy)
    for key in sorted({known[h]for h in candidate}):
        obj=json.loads(read(key))
        assert not obj.get('exceededTransferLimit') and obj['spatialReference']['wkid']==4326
        for f in obj['features']:
            h=str(f['attributes']['Hylak_id'])
            if h not in candidate or known[h]!=key:continue
            for ring in f['geometry']['rings']:
                poly=shapely.Polygon(ring)
                if not poly.is_valid:poly=poly.envelope
                shapely.prepare(poly)
                for xy in candidate[h]:
                    if poly.intersects(bbox[xy]):clash[xy].add(h)
    out=[];cert=[];excluded=Counter()
    for r in rows:
        if not present(r) or r['id']in ev:continue
        st=r['station'];pt=coord(r);lake,status=locations[pt]
        radius=float(r['radius_m'])
        if not lake:excluded['shore_lt_50m']+=1;continue
        if not 0<radius<=200:excluded['radius']+=1;continue
        if clash[pt]:excluded['competitor']+=1;continue
        if not code[st] or by_code[code[st]]!={lake} or by_site[st]!={lake}:excluded['lake_code']+=1;continue
        rec=dict(r,hylak_id=lake,spatial_status='within',station_kind='station_center_only',
            observed_by_utc=max(records[k]['fetched_utc']for k in (r['source_file'],r['geometry_file'],query[pt])))
        cert.append(dict(id=rec['id'],station=st,hylak_id=lake,source_lake_code=code[st],query_file=query[pt],
            buffer_m=250,minimum_clearance_m=50,radius_m=r['radius_m'],pixel_eligible=0))
        out.append(rec)
    return out,cert,dict(centres_excluded=excluded,centre_rows=len(out),additional_competitor_shapes=len(set(known.values())-{r['geometry_file']for r in rows+old}))
