"""Complete gaps in same-platform Sentinel-3 time series using the reviewed search queue."""
import collections,csv,gzip,json,re,time
import requests
from shapely.geometry import shape,Point
from .olci import ROOT,KEYS,LAND,PRODUCT,PREFIX,scene_file,inspect_scene,write
from .forecast import DATA,read
from .archive import day
from .spatial import utc

INPUT=DATA.parents[2]/'tasks/AlgaDoc-learning'
def rows(suffix):
    with (INPUT/f'AlgaDoc-OLCI-{suffix}-v3.csv').open(encoding='utf-8-sig')as f:return list(csv.DictReader(f))

def query(s,group):
    path=ROOT/'catalogue'/('window-v3-'+group['rank']+'.json.gz')
    if path.exists():return json.loads(gzip.decompress(path.read_bytes()))
    q=dict(collections=PRODUCT,bbox=','.join(group[k] for k in ('west','south','east','north')),
           datetime=group['search_from']+'T00:00:00Z/'+group['search_until']+'T23:59:59Z',limit=100,
           fields='id,bbox,geometry,properties.datetime,properties.eo:cloud_cover,'+
                  ','.join('assets.'+k+'.'+v for k in KEYS for v in ('href','file:size')))
    r=s.get(LAND,params=q,timeout=(8,32))
    if r.status_code==429:time.sleep(100)
    r.raise_for_status()
    items=[v for v in r.json()['features'] if all(k in v.get('assets',{}) and
          v['assets'][k]['href'].startswith(PREFIX) and '?' not in v['assets'][k]['href'] for k in KEYS)]
    write(path,items)
    time.sleep(1)
    return items

def compatible(v,g,anchors):
    date=v['properties']['datetime'][:10]
    if not g['search_from']<=date<=g['search_until'] or not v['id'].startswith(g['satellite']+'_'):return set()
    href=v['assets']['chl-nn']['href']
    stamps=re.findall(r'(\d{8})T\d{6}',href)
    if len(stamps)!=3 or '_'+g['processing']+'.SEN3/' not in href:return set()
    d=day(date)
    ready=max(d+3,day(stamps[2][:4]+'-'+stamps[2][4:6]+'-'+stamps[2][6:])+1)
    if ready>day(str(utc())):return set()
    footprint=shape(v['geometry'])
    if not footprint.is_valid or footprint.bounds[2]-footprint.bounds[0]>85:return set()
    matches=set()
    for a in anchors:
        t=day(a['issue'])
        if (t-30<=d and ready<=t and t+int(a['lead'])<=day(a['target_date'])<=t+int(a['lead'])+6
           and a['anchor'].startswith(g['satellite']+'_') and footprint.covers(Point(float(a['lon']),float(a['lat'])))):
            matches.add(a['hydrolakes'])
    return matches

def run():
    points=read('interior')
    anchors=collections.defaultdict(list)
    for a in rows('search-ids'):anchors[a['rank']].append(a)
    reserved={z['scene'] for z in rows('scenes')}
    reserved.update(p.stem for folder in ('observations','supplement','paired')for p in (ROOT/folder).rglob('*.json'))
    with requests.Session()as s:
        for g in rows('search'):
            if (ROOT/'pause').exists() or (ROOT/'pause-windows').exists():break
            rank=g['rank']
            try:
                scenes=query(s,g)
                options=[]
                for v in scenes:
                    if v['id'] in reserved or scene_file(v).exists():continue
                    ids=compatible(v,g,anchors[rank])&points.keys()
                    if ids:
                        cloud=float(v['properties'].get('eo:cloud_cover') or 50)
                        options.append((len(ids)*(1.05-cloud/100),v['id'],ids,v))
                if not options:
                    print(rank,'no candidate',len(scenes));continue
                _,name,ids,v=max(options,key=lambda r:r[:2])
                path=scene_file(v)
                reserved.add(name)
                result=inspect_scene(v,points,deadline=time.monotonic()+210)
                if path.exists():continue
                result.update(point_version=len(points),priority='same-platform history',search_rank=int(rank))
                write(path,result)
                print(rank,name,len(scenes),len(ids),len(result['values']),len(ids&result['values'].keys()))
            except (OSError,ValueError,KeyError,TimeoutError,requests.RequestException)as exc:
                print(rank,type(exc).__name__);time.sleep(4)
if __name__=='__main__':run()
