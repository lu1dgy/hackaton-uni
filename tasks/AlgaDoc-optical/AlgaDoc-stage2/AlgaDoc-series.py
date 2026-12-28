"""Candidate import built in memory. Never replace the coordinator's frozen input."""
import collections
import csv
import datetime as dt
import gzip
import importlib
import io
import json
import math
import os
from pathlib import Path
import sys
from unittest.mock import patch

sys.dont_write_bytecode=True
s=importlib.import_module('AlgaDoc-stations')
q,op,t=s.q,s.op,s.t
import numpy as np
v=importlib.import_module('AlgaDoc-verify')
check,save,DAY=op.check,op.save,op.DAY
DEST=s.HERE/'AlgaDoc-optical-history.json.gz'
PAIRS=s.HERE/'AlgaDoc-optical-stations.csv.gz'
AUDIT=s.HERE/'AlgaDoc-series-audit.json'
BASE=s.WORK/'AlgaDoc-original.json.gz'
SAMPLES=s.WORK/'AlgaDoc-stations.json.gz'
KEYS=v.KEYS


def inventory():
    files=op.discover()
    for p in sorted((s.WORK/'lakes').glob('*/*')):
        if p.parent.name.isdigit() and (p.name=='AlgaDoc-polygon.json' or p.name.endswith('.json.gz')):
            files[int(p.parent.name)].append(p)
    return files


def frozen(data):
    paths=inventory()
    wanted=set(data['inputs_sha256'])
    return {i:z for i,pp in paths.items() if (z:=[p for p in pp if op.relative(p) in wanted])}


def validate_import(blob,obj):
    from modules.outlook import optical_series as reader
    outputs={}
    original=Path.open
    class Output(io.BytesIO):
        def close(self):
            outputs[self.filename]=self.getvalue()
            super().close()
    def sandbox(path,mode='r',*args,**kwargs):
        if path==op.DEST and mode=='rb':
            return io.BytesIO(blob)
        if not set('wax+').intersection(mode):
            return original(path,mode,*args,**kwargs)
        check(path.name.startswith('AlgaDoc-'),'unexpected_import_output')
        f=Output()
        f.filename=path.name
        return f if 'b' in mode else io.TextIOWrapper(f,encoding=kwargs.get('encoding') or 'utf8')
    with patch.object(Path,'open',sandbox):
        reader.import_series()
    audit=json.loads(outputs['AlgaDoc-optical-audit.json'])
    reloaded=json.loads(gzip.decompress(outputs['AlgaDoc-optical-history.json.gz']))
    check(reloaded=={str(l['hydrolakes']):l for l in obj['lakes'] if l['days']},'import_rows')
    check(audit['sha256']==op.digest(blob) and audit['metrics']==obj['stats']['metrics'],'import_totals')
    return op.digest(Path(reader.__file__).read_bytes())


def stamp_of(scene):
    return dt.datetime.strptime(op.SCENE.fullmatch(scene)[5],'%Y%m%dT%H%M%S').replace(tzinfo=s.UTC)


def station_cell(g,x,y,obs):
    w,so,e,n=g['bounds']
    h,b=g['mask'].shape
    col=math.floor((x-w)*b/(e-w))
    row=math.floor((n-y)*h/(n-so))
    if not (0<=col<b and 0<=row<h and g['mask'][row,col]):
        return ['','','','','no_grid_center']
    cell=int(g['mask'][:row].sum()+g['mask'][row,:col].sum())
    dist=111320*math.hypot((g['xs'][cell]-x)*math.cos(math.radians(y)),g['ys'][cell]-y)
    val=obs[1][cell]
    good=np.isfinite(val)
    return [row,col,round(dist,1),round(float(val),6) if good else '', 'valid_center' if good else 'masked_center']


COLUMNS=('dataset field_id station station_kind hydrolakes country site lon lat datum field_date_local '
         'time_local timezone sample_time_utc satellite_date_utc satellite_date_local delta_local_days '
         'scene_time_utc_min scene_time_utc_max satellite_minus_field_hours_min satellite_minus_field_hours_max '
         'relation date_basis station_depth_top_m station_depth_bottom_m sampling method flag '
         'field_chl_ug_L source source_record source_url license available_utc observed_by_utc '
         'glcd_day olci_day glcd_pm1 olci_pm1 grid_sha256 row0 col0 center_distance_m '
         'grid_ndci center_status lake_ndci_median coverage change_per_day season_delta_median sd '
         'recent_fraction change_coverage season_coverage recent_coverage scenes '
         'catalog_created comparisons_created earliest_known_joint_utc all_scenes_within_24h '
         'strict_pre_sample field_time_basis resolution_m').split()


def pair(g,feature,r,obs,f,stamp,masked,times,clock):
    # The field calendar is local. Convert every contributing scene to this calendar.
    zone=s.local_zone(f)
    if zone is None:
        # Conservative US date-only fallback. All US local offsets must yield the same date.
        if f['country']!='United States':return None
        local={str((a+dt.timedelta(hours=j)).date()) for a in times for j in (-10,-4)}
        basis='US_offset_range_date_only'
    else:
        local={str(a.astimezone(zone).date()) for a in times}
        basis='to_local_zone'
    if len(local)!=1:return None
    local=local.pop()
    delta=(DAY(local)-DAY(f['date'])).days
    if abs(delta)>1:return None
    point=(f['lon'],f['lat'])
    if point not in masked:
        masked[point]=bool(s.contains(feature,[point])[0])
    if not masked[point]:return None
    sample=s.valid_time(f)
    check(max(times)<=stamp and (not sample or sample<=stamp),'future_match')
    m={k:f.get(k,'')for k in COLUMNS}
    c=station_cell(g,*point,obs)
    m.update(zip(('row0','col0','center_distance_m','grid_ndci','center_status'),c))
    # WQP is kept as a reference only. The original station archive is local.
    if f['dataset']=='WQP':
        for k in ('lon','lat','site','sampling','method','flag','time_local'):
            m[k]=''
    joint=''
    if r['comparisons_created'] and f['available_utc']:
        joint=max(dt.datetime.fromisoformat(r['comparisons_created']),dt.datetime.fromisoformat(f['available_utc']))
        if sample: joint=max(joint,sample)
        joint=joint.astimezone(s.UTC).isoformat()
    m.update(field_id=f['id'],field_date_local=f['date'],timezone=f['tz'],sample_time_utc=sample.isoformat() if sample else '',
             satellite_date_utc=r['date'],satellite_date_local=local,delta_local_days=delta,
             scene_time_utc_min=min(times).isoformat(),scene_time_utc_max=max(times).isoformat(),
             relation={0:'same_local_date',-1:'previous_local_date',1:'following_local_date'}[delta],
             date_basis=clock+'_'+basis,station_depth_top_m=f['depth_top_m'],station_depth_bottom_m=f['depth_bottom_m'],
             field_chl_ug_L=f['value'] if f['dataset']!='WQP' else '',
             grid_sha256=g['grid_id'],lake_ndci_median=r['ndci_median'],coverage=r['coverage'],
             scenes='|'.join(r['scenes']),catalog_created=r['catalog_created'],
             comparisons_created=r['comparisons_created'],earliest_known_joint_utc=joint)
    m['resolution_m']=t.resolution(g) if clock=='STAC' else ''
    m['strict_pre_sample']=0
    if sample:
        # Conservative hindcast: keep strictly earlier UTC days and known product release times.
        m['all_scenes_within_24h']=int(all(abs((z-sample).total_seconds())<=86400 for z in times))
        m['strict_pre_sample']=int(bool(r['comparisons_created']) and max(times)<sample and
            DAY(r['date'])<sample.date() and dt.datetime.fromisoformat(r['comparisons_created'])<=sample)
        m['field_time_basis']='provided_offset' if dt.time.fromisoformat(f['time_local']).utcoffset() is not None else (
            'provided_abbreviation' if f['tz'] in s.OFFSETS else 'station_zone')
        m['satellite_minus_field_hours_min']=round((min(times)-sample).total_seconds()/3600,3)
        m['satellite_minus_field_hours_max']=round((max(times)-sample).total_seconds()/3600,3)
    for k in KEYS:m[k]=r[k]
    for k in ('change','season','recent'):m[k+'_coverage']=r['support'][k][1]
    return m


def inspect(data,stamp,stations):
    by=collections.defaultdict(list)
    for f in stations['rows']:
        by[f['hydrolakes']].append(f)
    files=frozen(data)
    pairs=[]
    maps={}
    for l in data['lakes']:
        if not l['days']:continue
        i=l['hydrolakes']
        g,desc,frames=op.inputs(i,files[i],stamp.date(),[],{})
        check(desc==l,'source_changed')
        fpath=next(x for x in files[i] if op.relative(x)==l['polygon'])
        feature=json.loads(fpath.read_bytes())
        masked={}
        for j,r in enumerate(l['days']):
            v.reference(g,frames[:j+1],r)
            check(all(stamp_of(x)<=stamp for x in r['scenes']),'future_scene')
            if r['comparisons_created']:
                check(dt.datetime.fromisoformat(r['comparisons_created'])<=stamp,'future_catalog')
            if i not in by:
                continue
            if r['source'].startswith('optical/'):
                raw=json.loads(gzip.decompress((op.CACHE/r['source'].split('/',1)[1]).read_bytes()))
                times=[dt.datetime.fromisoformat(x['datetime']) for x in raw['metadata']]
                check(len(times)==len(r['scenes']) and all(str(x.date())==r['date']for x in times),'utc_dates')
                clock='STAC'
            else:
                times=[stamp_of(x) for x in r['scenes']]
                clock='tile_start'
            for f in by.get(i,[]):
                if abs((DAY(f['date'])-DAY(r['date'])).days)>2:continue
                a=pair(g,feature,r,frames[j],f,stamp,masked,times,clock)
                if a:pairs.append(a)
        if i in q.RESERVED or not l['polygon'].startswith('optical/'):continue
        retrieved=dt.datetime.fromtimestamp(max(p.stat().st_mtime for p in files[i]),s.UTC).date().isoformat()
        maps[i]=v.atlas(g,l,frames,data['as_of'],retrieved)
    check(len({(p['field_id'],p['hydrolakes'],p['satellite_date_utc'])for p in pairs})==len(pairs),'duplicate_pair')
    return pairs,maps


def summarize(rows):
    return dict(pairs=len(rows),field_ids=len({r['field_id']for r in rows}),
        stations=len({(r['dataset'],r['station'])for r in rows}),lakes=len({r['hydrolakes']for r in rows}),
        lake_days=len({(r['hydrolakes'],r['satellite_date_utc'])for r in rows}),
        gap_pairs=sum(not r['glcd_pm1'] and not r['olci_pm1'] for r in rows),
        valid_center=sum(r['center_status']=='valid_center' for r in rows),
        countries=dict(collections.Counter(r['country'] for r in rows)),
        all_four=sum(all(r[k] is not None for k in KEYS) for r in rows))


def diff(data):
    if not BASE.exists():
        op.atomic(BASE,op.DEST.read_bytes())
    old=json.loads(gzip.decompress(BASE.read_bytes()))
    def index(h):
        return {(l['hydrolakes'],r['date']):r for l in h['lakes'] for r in l['days']}
    before,after=index(old),index(data)
    check(before.keys()<=after.keys(),'lost_existing_date')
    changed=[]
    for id_,r in before.items():
        for k in ('date','cells','coverage','sd','ndci_median','source','scenes'):
            check(r[k]==after[id_][k],'changed_original_observation')
        for k in KEYS:
            if r[k]!=after[id_][k]:
                changed.append([*id_,k,r[k],after[id_][k]])
    check(all(data['inputs_sha256'][k]==x for k,x in old['inputs_sha256'].items()),'original_input_replaced')
    return dict(initial=old['stats'],sha256=op.digest(BASE.read_bytes()),recomputed_after_backfill=changed,
                additional_days=len(after)-len(before),additional_lakes=data['stats']['lakes']-old['stats']['lakes'],
                increments={k:data['stats']['metrics'][k]-old['stats']['metrics'][k] for k in KEYS})


def generate(verify=False):
    if verify:
        expected=json.loads(AUDIT.read_bytes())
        stamp=dt.datetime.fromisoformat(expected['snapshot_utc'])
        src=json.loads(gzip.decompress(DEST.read_bytes()))
        files=frozen(src)
    else:
        files=inventory()
        stamp=s.now()
    stations=json.loads(gzip.decompress(SAMPLES.read_bytes()))
    check(dt.datetime.fromisoformat(stations['audit']['snapshot_utc'])<=stamp,'station_snapshot')
    check(not s.stamps(stations['rows'],stamp),'future_field')
    check(all(not r['available_utc'] or dt.datetime.fromisoformat(r['available_utc'])<=stamp
              for r in stations['rows']),'future_availability')
    data=op.compile_history(stamp.date(),files)
    data['snapshot_utc']=stamp.isoformat()
    check(not data['issues'],str(data['issues'][:2]))
    blob=gzip.compress(op.pack(data),mtime=0)
    changes=diff(data)
    pairs,maps=inspect(data,stamp,stations)
    code=validate_import(blob,data)
    b=gzip.compress(s.csv_bytes(pairs,COLUMNS),mtime=0)
    fresh=[l for l in data['lakes'] if l['polygon'].startswith('optical/AlgaDoc-stage2/') and l['days']]
    audit=dict(snapshot_utc=stamp.isoformat(),stats=data['stats'],comparison=changes,station_audit=stations['audit'],
               linked=summarize(pairs),same_day=summarize([m for m in pairs if m['delta_local_days']==0]),
               within_24h=summarize([m for m in pairs if m['all_scenes_within_24h']==1]),
               strict_pre_sample=summarize([m for m in pairs if m['strict_pre_sample']==1]),
               distributions={k:dict(collections.Counter(str(m[k]) for m in pairs)) for k in
                    ('dataset','center_status','field_time_basis','relation','station_kind')},
               paired_metrics={k:sum(m[k] is not None for m in pairs) for k in KEYS},
               paired_days={k:len({(m['hydrolakes'],m['satellite_date_utc'])for m in pairs if m[k] is not None}) for k in KEYS},
               all_four=sum(all(r[k] is not None for k in KEYS)for l in data['lakes']for r in l['days']),
               hashes={DEST.name:op.digest(blob),PAIRS.name:op.digest(b),'optical_series.py':code},
               campaign={l['hydrolakes']:len(l['days']) for l in fresh},export=sorted(maps))
    for i,out in maps.items():
        name=f'AlgaDoc-spatial-{i}.json'
        audit['hashes']['export/'+name]=op.digest(op.pack(out))
    if verify:
        check(DEST.read_bytes()==blob and PAIRS.read_bytes()==b,'candidate_changed')
        check(json.loads(op.pack(audit))==expected,'audit_drift')
        for name,sha in expected['hashes'].items():
            if name!='optical_series.py':check(op.digest((s.HERE/name).read_bytes())==sha,'checksum_'+name)
    else:
        for i,out in maps.items():save(s.HERE/'export'/f'AlgaDoc-spatial-{i}.json',out)
        op.atomic(PAIRS,b)
        op.atomic(DEST,blob)
        save(AUDIT,audit)
    print({k:audit[k] for k in ('stats','linked','same_day','campaign')})
    return audit


def guard(event,args):
    if event=='open':
        path,mode,flags=args
        if not isinstance(path,int) and flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC):
            check(any(Path(os.fsdecode(path)).resolve().is_relative_to(p.resolve()) for p in (op.CACHE,s.HERE)),'foreign_write')
    if event in ('socket.connect','socket.getaddrinfo'):
        raise PermissionError('offline verification')


if __name__=='__main__':
    sys.addaudithook(guard)
    generate('--verify' in sys.argv)
