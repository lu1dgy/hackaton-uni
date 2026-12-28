"""AlgaDoc resumable global polygon job queue. One network worker, no shared writes."""
import argparse
import csv
import collections
import datetime as dt
import gzip
import importlib
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
import numpy as np
transport = importlib.import_module('AlgaDoc-transport')
op = transport.op
from modules.outlook.atlas import LAKES
from modules.outlook.sources import DATA

CACHE, check, save = op.CACHE, op.check, op.save
INDEX = DATA/'AlgaDoc-outlook.csv'
PLAN = CACHE/'AlgaDoc-queue.json'
RESERVED = set(LAKES) | {1591,1361,982,1698,759,1251,870,1692,154,1304,1381,992,70,695,163,1517,10626,9809,143}


def excluded():
    ids = set()
    for p in DATA.glob('AlgaDoc-spatial-*.json'):
        i = int(p.stem.rsplit('-',1)[1])
        # The primary importer can already be displaying a partial result
        # from this queue. Do not mistake that for an independent download.
        if (base(i)/'AlgaDoc-polygon.json').is_file() and i not in RESERVED:
            try:
                doc = json.loads(p.read_bytes())
                latest = doc['optical'][0]
                raw = base(i)/f"AlgaDoc-{latest['date']}.json.gz"
                src = json.loads(gzip.decompress(raw.read_bytes()))
                if (doc.get('purpose') in ('verified optical archive','regional check')
                    and src['hydrolakes']==i and src['frame'][4]==latest['scenes']):
                    continue
            except (OSError,ValueError,KeyError,IndexError):
                pass
        ids.add(i)
    for path in op.RAW.glob('frame*_*'):
        name,kind=path.name.split('_',1)
        if name[5:].isdigit() and (kind=='s2' or kind.isdigit()) and path.stat().st_size>2:
            ids.add(int(name[5:]))
    ids.update(int(p.name.split('_')[0]) for p in (op.RAW/'ndci').glob('*') if p.name.split('_')[0].isdigit())
    return ids | RESERVED


def candidates(path, day):
    by = {}
    with path.open(encoding='utf-8-sig') as fh:
        for r in csv.DictReader(fh):
            i = int(r['hydrolakes'])
            if i <= 0:
                continue
            lat, lon = float(r['lat']), float(r['lon'])
            check(-90 <= lat <= 90 and -180 <= lon <= 180, 'coordinates')
            dates = [r.get(k,'') for k in ('last_OLCI','last_Aqua','last_GLCD','last_in_situ_turbidity','last_joint_CCI_day')]
            fresh = max((s for s in dates if s and op.DAY(s) <= day), default='')
            by[i] = dict(id=i, country=r['country'], lat=lat, lon=lon, fresh=fresh,
                         cell=[int((lat+90)//20), int((lon+180)//30)])
    return by


def ordering(by, blocked):
    """Round-robin across geographic cells, then countries, within recency bands."""
    regions = collections.defaultdict(list)
    countries = collections.Counter()
    def key(r):
        return -op.DAY(r['fresh']).toordinal() if r['fresh'] else 0, r['id']
    for r in sorted(by.values(), key=key):
        if r['id'] in blocked:
            continue
        cell = tuple(r['cell'])
        regions[cell].append((countries[r['country']], r))
        countries[r['country']] += 1
    priority = []
    for group in regions.values():
        for n,(k,r) in enumerate(group):
            stamp = key(r)[0]
            priority.append((stamp//14, n, k, stamp, r['id']))
    return [a[-1] for a in sorted(priority)]


def create(path, day, ids, all_csv):
    blocked = excluded()
    by = candidates(path, day)
    check(all(i>0 for i in ids), 'positive_hydrolakes_id_required')
    order = list(dict.fromkeys([i for i in ids if i not in blocked]+(ordering(by, blocked) if all_csv else [])))
    obj = dict(as_of=str(day), csv_sha256=op.digest(path.read_bytes()), indexed=len(by),
               reserved=sorted(RESERVED), excluded=sorted(blocked), order=order,
               targets={str(i):by.get(i, dict(id=i)) for i in order}, state={})
    save(PLAN, obj)
    print('eligible',len(order),'excluded requested',sorted(blocked.intersection(ids)),'first',order[:12])
    return obj


def base(i):
    return CACHE/'lakes'/str(i)


def polygon(net, target):
    i = target['id']
    path = base(i)/'AlgaDoc-polygon.json'
    shared = op.RAW/f'p{i}'
    if path.exists():
        f=json.loads(path.read_bytes())
    elif shared.is_file():
        f=json.loads(shared.read_bytes())
    else:
        f=net.polygon(i)
    g, desc = op.geometry(i, f)
    if 'lat' in target:
        w,s,e,n = g['bounds']
        check(w-.01 <= target['lon'] <= e+.01 and s-.01 <= target['lat'] <= n+.01, 'index_outside_geometry')
    if not path.exists():
        save(path, f)
    return g


def usable(item, g, lo, hi, cutoff, max_degraded=0):
    p = item['properties']
    day = op.DAY(p['datetime'][:10])
    m = op.SCENE.fullmatch(item['id'])
    check(item['collection'] == 'sentinel-2-c1-l2a' and m and lo <= day <= hi
          and dt.datetime.strptime(m[5], '%Y%m%dT%H%M%S').date() == day, 'scene_identity')
    check(p.get('s2:product_type') == 'S2MSI2A' and 0 <= p['eo:cloud_cover'] <= 85, 'qa_cloud_or_product')
    check(0 <= p['s2:degraded_msi_data_percentage'] <= max_degraded, 'qa_degraded')
    check(op.DAY(p['created'][:10]) <= cutoff, 'catalog_after_cutoff')
    check(p.get('mgrs:utm_zone') == int(m[1]) and p.get('mgrs:grid_square') == m[3]+m[4]
          and p.get('mgrs:latitude_band') == m[2], 'tile_identity')
    w,s,e,n = item['bbox']
    sel = (g['xs']>=w)&(g['xs']<=e)&(g['ys']>=s)&(g['ys']<=n)
    share = float(g['weights'][sel].sum())
    check(share >= .01, 'tile_outside')
    op.footprint(g,m)
    return str(day), share


def mosaic(net, g, d, items, cutoff, max_degraded):
    i = g['id']
    path = base(i)/f'AlgaDoc-{d}.json.gz'
    if path.exists():
        obj = json.loads(gzip.decompress(path.read_bytes()))
        check(obj['hydrolakes'] == i and op.DAY(obj['created'][:10]) <= cutoff, 'frame_metadata')
        check(all(m.get('s2:degraded_msi_data_percentage',0)<=max_degraded for m in obj['metadata']), 'cached_qa_limit')
        return op.validate(g, obj['frame'], cutoff, obj['grid_sha256'])
    x = np.full(len(g['xs']),np.nan)
    aux = x.copy()
    scenes, metadata = [], []
    for _,item in sorted(items, key=lambda t:(-t[0],t[1]['properties']['eo:cloud_cover'],t[1]['id']))[:6]:
        if i in excluded():
            raise transport.Limit('externally_reserved')
        a,b = transport.tile(net, item, g, ~np.isfinite(x))
        mask = np.isfinite(a) & ~np.isfinite(x)
        if mask.any():
            x[mask],aux[mask] = a[mask],b[mask]
            scenes.append(item['id'])
            p = item['properties']
            metadata.append({k:p[k] for k in ('created','datetime','eo:cloud_cover','proj:epsg','s2:degraded_msi_data_percentage')})
        if g['weights'][np.isfinite(x)].sum()>.90:
            break
    c = float(g['weights'][np.isfinite(x)].sum())
    row = op.validate(g,(d,x,aux,c,scenes),cutoff,g['grid_id'])
    obj = dict(hydrolakes=i, grid_sha256=g['grid_id'], metadata=metadata,
               resolution_m=transport.resolution(g), created=max(m['created'] for m in metadata),
               frame=[d,*[[float(v) if np.isfinite(v) else None for v in a] for a in (x,aux)],c,scenes])
    save(path,obj)
    return row


def period(net, g, lo, hi, cutoff, count, state, max_degraded, plan, center=None):
    key = str(lo)+'/'+str(hi)
    record = state.setdefault('periods',{}).setdefault(key,dict(skipped={},accepted={},rejected={}))
    if center:
        # Reuse a complete, already sampled anniversary window, even if
        # the most recent qualifying observation has moved a few days.
        cached = []
        for path in base(g['id']).glob('AlgaDoc-*.json.gz'):
            d = path.name[8:-8]
            if str(lo) <= d <= str(hi):
                try:
                    row = mosaic(net,g,d,[],cutoff,max_degraded)
                    check(row[0]==d,'cache_day_mismatch')
                    cached.append(row)
                except ValueError as exc:
                    if str(exc) != 'cached_qa_limit':
                        raise
        if len(cached)>=count:
            rows=sorted(cached,key=lambda f:(abs((op.DAY(f[0])-center).days),-f[3]))[:count]
            for f in rows:
                record['accepted'][f[0]]=round(f[3],6)
            record['reused']=True
            save(PLAN,plan)
            return rows
    obj = net.search(g,lo,hi)
    groups = collections.defaultdict(list)
    record['matched'] = obj.get('numberMatched')
    record['returned'] = len(obj['features'])
    for item in obj['features']:
        try:
            day, area = usable(item,g,lo,hi,cutoff,max_degraded)
            groups[day].append((area,item))
        except (ValueError, KeyError) as exc:
            record['skipped'][item['id']] = str(exc)
    keys = sorted(groups, reverse=True)
    if center:
        keys.sort(key=lambda s:(abs((op.DAY(s)-center).days),min(a['properties']['eo:cloud_cover'] for _,a in groups[s])))
    rows = []
    for d in keys[:count+6]:
        if d in record['rejected']:
            continue
        try:
            row = mosaic(net,g,d,groups[d],cutoff,max_degraded)
        except ValueError as exc:
            if str(exc) not in ('few_cells','low_area'):
                raise
            record['rejected'][d] = str(exc)
        else:
            rows.append(row)
            record['accepted'][d] = round(row[3],6)
        print(g['id'],d,record['accepted'].get(d,record['rejected'].get(d)),net.stats,flush=True)
        save(PLAN,plan)
        if len(rows) == count:
            break
    if not rows:
        record['gap'] = 'no_usable_dates' if groups else 'no_eligible_scenes'
    return rows


def process(net, target, day, state, plan, recent, years, per_year, max_degraded):
    g = polygon(net,target)
    state['resolution_m'] = transport.resolution(g)
    state['grid_sha256'] = g['grid_id']
    frames = period(net,g,day-dt.timedelta(days=op.SPAN),day,day,recent,state,max_degraded,plan)
    if not frames:
        return 'no_recent'
    for j in range(1,years+1):
        center = op.anniversary(op.DAY(frames[0][0]),j)
        period(net,g,center-dt.timedelta(days=op.WINDOW),center+dt.timedelta(days=op.WINDOW),
               day,per_year,state,max_degraded,plan,center)
    return 'done'


def run(net, args):
    plan = json.loads(PLAN.read_bytes())
    day = op.DAY(plan['as_of'])
    check(day <= op.spatial.utc(), 'future_cutoff')
    config = [args.recent,args.years,args.per_year,args.max_degraded]
    count = 0
    for i in plan['order']:
        if count >= args.limit:
            break
        state = plan['state'].setdefault(str(i),{})
        if i in excluded():
            state.update(status='reserved')
            continue
        if len(state.get('config',[]))==3:
            state['config'].append(0)
        if state.get('status') in ('done','no_recent') and state.get('config')==config:
            continue
        if state.get('status') == 'error' and not args.retry:
            continue
        count += 1
        if state.get('config',config)[-1] != args.max_degraded:
            state.pop('periods',None)
        state.update(status='running',config=config)
        state.pop('error',None)
        save(PLAN,plan)
        try:
            state['status'] = process(net,plan['targets'][str(i)],day,state,plan,*config)
        except transport.Limit as exc:
            state.update(status='pending',error=str(exc))
            save(PLAN,plan)
            print(str(exc),net.stats)
            break
        except Exception as exc:
            state.update(status='error',error=type(exc).__name__+' '+str(exc)[:220])
        print(i,state['status'],state.get('error',''),net.stats,flush=True)
        save(PLAN,plan)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='action',required=True)
    p = sub.add_parser('plan')
    p.add_argument('--as-of',type=op.DAY,required=True)
    p.add_argument('--ids',type=int,nargs='+',default=[])
    p.add_argument('--csv',type=Path,default=INDEX)
    p.add_argument('--include-csv',action='store_true')
    r = sub.add_parser('run')
    r.add_argument('--limit',type=int,default=1)
    r.add_argument('--recent',type=int,default=4)
    r.add_argument('--years',type=int,choices=range(4),default=2)
    r.add_argument('--per-year',type=int,default=1)
    r.add_argument('--max-degraded',type=float,default=0,
                   help='maximum STAC degraded MSI percentage per tile, from 0 to 0.05')
    r.add_argument('--mb',type=float,default=100)
    r.add_argument('--retry',action='store_true')
    args = parser.parse_args()
    net = transport.Network(allowance=getattr(args,'mb',0)*1e6)
    try:
        if args.action=='plan':
            check(args.as_of <= op.spatial.utc(), 'future_cutoff')
            create(args.csv,args.as_of,args.ids,args.include_csv or not args.ids)
        else:
            check(min(args.limit,args.recent,args.per_year,args.mb)>0,'positive_limits')
            check(0 <= args.max_degraded <= 0.05,'qa_limit')
            run(net,args)
    finally:
        net.close()


if __name__ == '__main__':
    main()
