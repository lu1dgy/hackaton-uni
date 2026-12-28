"""Incremental OLCI acquisition on the AlgaDoc interior grids. Run before fresh."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
import datetime as dt
import gzip
import json
import time
from functools import lru_cache


from .forecast import read
from .olci import ROOT, catalogue, inspect_scene, scene_file, targets, utc, write
from .updated import eligibility
from .archive import day


def fetch_catalogue(query):
    key, x, y, start, end = query
    cache = ROOT/'refresh'/f'{key}_{start}_{end}.json.gz'
    if cache.exists():
        return json.loads(gzip.decompress(cache.read_bytes()))
    try:
        items = catalogue(x, y, start, end, 24, deadline=time.monotonic()+35)
        if items:
            write(cache, items)
        return items
    except (OSError, TimeoutError, ValueError, KeyError):
        return None


@lru_cache(maxsize=1)
def grids():
    points = {**read('station-interior'), **read('interior')}
    return {i:p for i,p in points.items() if p and len(p[-1]) >= 3}


def download(item):
    points = grids()
    try:
        record = inspect_scene(item,points,deadline=time.monotonic()+75)
        record['point_version'] = len(points)
        write(scene_file(item),record)
        d = day(record['date'])
        good = sum(eligibility('olci',d+3,[record['date'],*v])=='ok' for v in record['values'].values())
        return Counter(downloaded=1,checks=len(record['checked']),observations=len(record['values']),screened=good)
    except (OSError, KeyError, RuntimeError, ValueError, TimeoutError):
        return Counter(failed_scenes=1)


def collect(workers, max_scenes, focus):
    points = grids()
    date = utc()
    week = [(k,x,y,str(date-dt.timedelta(days=10)),str(date)) for k,x,y in targets(points)]
    gaps = []
    for k in focus:
        if k not in points:
            raise ValueError('No interior grid for '+k)
        x, y = points[k][-1][len(points[k][-1])//2]
        for month in read('observation-index').get(k,{}).get('olci',{}).get('missing_months',[]):
            start = dt.date.fromisoformat(month+'-01')
            end = min(date,(start+dt.timedelta(days=32)).replace(day=1)-dt.timedelta(days=1))
            if start <= end:
                gaps.append((k,x,y,str(start),str(end)))
    stats = Counter(grids=len(points),queries=len(week),gaps=len(gaps))
    with ThreadPoolExecutor(workers) as pool:
        batches = list(pool.map(fetch_catalogue,gaps+week))
    picked = set()
    queue = []
    for j,items in enumerate(batches):
        if items is None:
            stats['failed_queries'] += 1
            continue
        # One new clear scene per geographic target, with a common mask for all lakes in its footprint.
        def order(item):
            prop = item['properties']
            age = (date-dt.date.fromisoformat(prop['datetime'][:10])).days
            return (age<3, float(prop.get('eo:cloud_cover') or 0)+min(age,10)*2)
        for item in sorted(items,key=order):
            path = scene_file(item)
            if item['bbox'][2]-item['bbox'][0] > 85 or path.exists() or item['id'] in picked:
                continue
            if (ROOT/'supplement'/path.parent.name/path.name).exists():
                continue
            picked.add(item['id'])
            queue.append(item)
            break
    print(dict(stats), 'new scenes queued',len(queue),flush=True)
    with ProcessPoolExecutor(workers) as pool:
        for n,counts in enumerate(pool.map(download,queue[:max_scenes]),1):
            stats.update(counts)
            if n%10==0:
                print(n,dict(stats),flush=True)
    print(dict(stats),flush=True)


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--workers',type=int,default=4)
    parser.add_argument('--max-scenes',type=int,default=None)
    parser.add_argument('--fill-months',nargs='*',default=[])
    args = parser.parse_args()
    collect(args.workers,args.max_scenes,args.fill_months)
