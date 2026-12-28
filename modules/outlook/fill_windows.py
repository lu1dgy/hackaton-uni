"""Fetch recommended same-product pairs from the local STAC cache, prioritising shared scenes."""
from .olci import ROOT,scene_file,inspect_scene,write
from .forecast import read,DATA
from .spatial import utc
import concurrent.futures as cf
import gzip,json,csv,time,datetime as dt

def run():
    path=DATA.parents[2]/'tasks/AlgaDoc-learning/AlgaDoc-OLCI-scenes-v3.csv'
    with path.open()as f:ranked=list(csv.DictReader(f))
    desired={v['scene']:v for v in ranked}
    assert len(desired)==len(ranked)
    existing={json.loads(f.read_bytes())['scene'] for folder in ('observations','supplement') for f in (ROOT/folder).glob('*/*.json')}
    items={}
    for f in (ROOT/'catalogue').glob('*.json.gz'):
        try:group=json.loads(gzip.decompress(f.read_bytes()))
        except (OSError,ValueError):continue
        for s in group:
            k=s['id']
            if k not in desired or k in existing:continue
            if s['properties']['datetime'][:10]!=desired[k]['date']or desired[k]['date']>str(utc()):continue
            if not scene_file(s).exists():items[k]=s
    points=read('interior')
    print('Ranked',len(ranked),'available',len(items))
    def task(v):
        k=v['scene']
        if (ROOT/'pause').exists()or (ROOT/'pause-windows').exists()or k not in items:return
        item=items[k];out=scene_file(item)
        if out.exists():return
        try:
            result=inspect_scene(item,points,deadline=time.monotonic()+230)
            if out.exists():return
            result['point_version']=len(points)
            result['priority']='paired future window'
            write(out,result)
            print(v['rank'],v['date'],len(result['values']),len(set(result['values'])&set(v['hydrolakes'].split())))
        except Exception as e:
            print(v['rank'],type(e).__name__);time.sleep(3)
    with cf.ThreadPoolExecutor(2)as pool:list(pool.map(task,ranked))
if __name__=='__main__':run()
