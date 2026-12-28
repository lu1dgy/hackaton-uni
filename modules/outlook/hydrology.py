"""Validate independent water level tracks and paired-depth temperature contrasts."""
import json,gzip,hashlib,math,zipfile
from collections import Counter
from .archive import DATA,CACHE,day,iso
from .forecast import read
from .spatial import utc
from .field import save
ROOT=DATA.parents[2]/'tasks'
def package(folder,name):
    blob=(ROOT/('AlgaDoc-'+folder)/('AlgaDoc-'+name+'.json.gz')).read_bytes()
    return json.loads(gzip.decompress(blob)), hashlib.sha256(blob).hexdigest()
def summary(rows,sha):
    return dict(sha256=sha,rows=len(rows),lakes=len({i for i,d,c in rows}),countries=len({c for i,d,c in rows}),
                first=min(d for i,d,c in rows),last=max(d for i,d,c in rows),lake_days=len({(i,d) for i,d,c in rows}),
                last30_lakes=len({i for i,d,c in rows if 0<=day(str(utc()))-day(d)<=30}))
def profiles():
    obj,sha=package('mixing','contrasts')
    records=[];seen=set()
    extra={}
    known=set(read('lakes'))|set(read('more-lakes'))|set(read('optical-sites'))|set(read('field-index'))
    for i,a in obj.items():
        assert i.isdigit()
        for r in a:
            identity=(i,r['source'],r['station'],r['date'],r['time_local'],tuple(r['ids']))
            assert identity not in seen and r['ids'] and r['source'] in ('WQP','VESLA','ACT')
            seen.add(identity)
            assert '2023-01-01'<=r['date']<=str(utc()) and iso(day(r['date']))==r['date']
            assert 0<=r['upper_m']<=1 and r['lower_m']-r['upper_m']>=1-1e-7
            assert -3<=min(r['upper_c'],r['lower_c'])<=max(r['upper_c'],r['lower_c'])<=50
            assert abs(r['delta_c']-(r['upper_c']-r['lower_c']))<1e-5
            records.append((i,r['date'],r['country']))
        a.sort(key=lambda r:(r['date'],r['time_local'],r['station']))
        # The registry identifies a sampling station, independent of the satellite
        # catalogue. Rebuilding after a lake is added must preserve its station.
        if i!='805':
            assert i in known, 'Profile series needs a validated location'
            continue
        import shapely
        geometry=json.loads(gzip.decompress((CACHE/'shore/glcd-800.json.gz').read_bytes()))
        assert not geometry.get('exceededTransferLimit') and geometry['spatialReference']['wkid']==4326
        feature=next(f for f in geometry['features'] if str(f['attributes']['Hylak_id'])==i)
        polygons=[shapely.Polygon(ring)for ring in feature['geometry']['rings']]
        for poly in polygons:shapely.prepare(poly)
        for x,y in set((r['lon'],r['lat'])for r in a):
            assert sum(p.contains(shapely.Point(x,y))for p in polygons)%2==1
        ref=next(r for r in a if r['station']=='21VASWCB-4AROA022.52')
        assert (ref['lat'],ref['lon'],ref['datum'])==(36.5692,-78.3456,'NAD83')
        extra[i]=[ref['lat'],ref['lon'],ref['country'],'John H. Kerr Reservoir',ref['station'],ref['datum']]
    meta=summary(records,sha)
    save('contrasts',obj)
    save('flow-sites',extra)
    return meta
def levels():
    obj,sha=package('levels','levels')
    assert 'NASA' in obj['credit'] and 'USDA' in obj['credit']
    assert obj['columns']==['date','source_hhmm','cycle','egm2008_m','relative_m','relative_error_m','provisional']
    assert obj['cutoff_exclusive']<=str(utc())
    records=[];seen=set();provisional=0;tracks=0
    for i,data in obj['lakes'].items():
        assert i.isdigit() and data['series']
        for q in data['series']:
            tracks+=1
            assert q['url'].startswith('https://earth.gsfc.nasa.gov/gwm/') and len(q['sha256'])==64
            assert q['period_days'] in (10,27)
            values=q['rows']
            assert values and values==sorted(values)
            for d,t,cy,el,rel,err,flag in values:
                key=(q['target'],q['mission'],q['version'],q['pass_no'],cy)
                assert key not in seen and flag in (0,1)
                seen.add(key)
                assert '2023-01-01'<=d<obj['cutoff_exclusive'] and iso(day(d))==d
                assert all(math.isfinite(x)for x in [el,rel,err]) and err>=0 and abs(el-rel-q['offset_egm2008_m'])<=.0151
                provisional+=flag
                records.append((i,d,data['country']))
            if q['latest_change']:
                first,last,n,delta=q['latest_change']
                a,b=values[-2:]
                assert first==a[0] and last==b[0] and day(last)-day(first)==n and b[2]==a[2]+1
                assert abs(n-q['period_days'])<=1 and abs(b[4]-a[4]-delta)<.011
                assert bool(a[-1] or b[-1])==bool(q['latest_change_provisional'])
    meta=summary(records,sha)
    meta.update(tracks=tracks,preliminary_rows=provisional,credit=obj['credit'])
    save('levels',obj)
    return meta
def run():
    report=dict(profiles=profiles(),levels=levels())
    print(report)
    (DATA/'AlgaDoc-hydrology.json').write_text(json.dumps(report,ensure_ascii=False,indent=1))
if __name__=='__main__':run()
