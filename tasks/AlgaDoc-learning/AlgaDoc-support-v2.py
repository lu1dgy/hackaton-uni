"""Additional support diagnostics; diagnostics never estimate model weights or fill missing values."""
import runpy
from pathlib import Path
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-check-v2.py'))).items() if not k.startswith('_')})
def historical(tag,d):
 # A deliberately optimistic count: ignore processing and geometry for this upper bound only.
 # Days only. No older concentrations are used in the model or matched as inputs.
 path=CACHE/('AlgaDoc-OLCI-earlier-'+tag+'.json.gz')
 if not path.exists():
  dates=defaultdict(set);files={}
  cutoff=dt.datetime.fromisoformat(d['as_of']).timestamp()
  for folder in ('observations','supplement'):
   for f in sorted((ROOT/folder).glob('*/*.json')):
    if f.parent.name>='2023' or f.stat().st_mtime>cutoff:continue
    raw=f.read_bytes();o=json.loads(raw)
    assert o['date']<'2023-01-01'
    for i,v in o['values'].items():
     if quality(v):dates[i].add(o['date'])
    files[str(f.relative_to(ROOT))]=sha(raw)
  obj=dict(days={i:sorted(days) for i,days in dates.items()},files=files)
  f=CACHE/(path.name+'.partial');f.write_bytes(gzip.compress(pack(obj),mtime=0));f.replace(path)
 return read(path),sha(path.read_bytes())
def analyse(tag,v,where=HERE):
 d=read(snapshot(tag));good,nominal,_,_,_=observations(d)
 asof=day(d['as_of'][:10]);pairs=windows(good,asof)
 rows=csv_in(fpath('pairs',v));assert len(rows)==len(pairs)
 earlier,digest=historical(tag,d)
 dates=defaultdict(set,{i:set(map(day,a))for i,a in earlier['days'].items()})
 for x in nominal:dates[x.i].add(x.date)
 upper=[]
 for r in rows:
  t=day(r['issue']);h=int(r['lead']);i=r['hydrolakes'];prior={a for a in dates[i] if a<t-30}
  season={a for a in prior if abs((a-t-h-3+182.62125)%365.2425-182.62125)<=28}
  upper.append(dict(hydrolakes=i,lead=h,issue=r['issue'],earlier_dates_upper_bound=len(prior),
     seasonal_upper_bound=len(season),minimum_more_dates=max(0,60-len(prior)),minimum_more_seasonal=max(0,12-len(season))))
 # Strict subset retaining the spacecraft as part of the product key.
 sensor_days=defaultdict(list);duplicate=defaultdict(lambda:defaultdict(list))
 for x in good:
  sensor_days[x.key[:3]].append(x)
  duplicate[x.series,x.date][x.key[:3]].append(x)
 sensor_pairs={k:windows(a,asof)for k,a in sensor_days.items()}
 both=sorted(set().union(*(p.keys()for p in sensor_pairs.values())))
 assert set(both)<=set(pairs)
 same=Counter(k[2] for k in both)
 same_as_selected=Counter(k[2] for k,(x,y,_,_)in pairs.items() if all(o.key[:3]==x.key[:3] for o in y))
 sensor_overlap=[]
 for ((i,ver,g),date),tracks in sorted(duplicate.items()):
  if not all(k in tracks for k in ['S3A','S3B']):continue
  a,b=[choose(tracks[k],asof) for k in ['S3A','S3B']]
  sensor_overlap.append(dict(hydrolakes=i,date=iso(date),version=ver,grid_sha256=g,scene_a=a.key,scene_b=b.key,
   a_mg_m3=a.chl,b_mg_m3=b.chl,absolute_difference=abs(a.chl-b.chl),a_n=a.n,b_n=b.n,total=a.total))
 assert not any(d0<day('2017-01-01')for s in dates.values()for d0 in s)
 # Reconcile the fixed queue with the latest local snapshot without assigning observations to unprocessed scenes.
 prev=csv_in(fpath('priority','v2'));rr=csv_in(fpath('scenes','v2'))
 nowkeys={o['scene'] for o in d['rows'].values()}
 obs={(i,t,h) for i,t,h,_,_ in pairs};new=defaultdict(list);matrix=[]
 status=Counter()
 for r in prev:
  k=(r['hydrolakes'],day(r['issue']),int(r['lead']))
  if k in obs:result='already_paired'
  elif r['candidate_scene']in nowkeys:result='processed_no_eligible_pair'
  else:result='unverified_candidate'
  status[result]+=1
  if result=='unverified_candidate':new[k[2],r['split']].append(r)
 for h in LEADS:
  for part in ['fit','dev','time','geo']:
   a=[r for r in rows if int(r['lead'])==h and r['split']==part]
   p=new[h,part];cut=250 if part=='fit' else 100
   matrix.append(dict(lead=h,split=part,observed_windows=len(a),observed_lakes=len({r['hydrolakes']for r in a}),
    distinct_input_days=len({(r['hydrolakes'],r['input_date'])for r in a}),observed_tiles=len({r['tile'] for r in a}),
    prospective_windows=len(p),prospective_tiles=len({r['tile'] for r in p}),max_total_planned_windows=len(a)+len(p),
    max_planned_lakes=len({r['hydrolakes']for r in a+p}),remaining_planned_row_gap=max(0,cut-len(a)-len(p)),
    remaining_planned_lake_gap=max(0,20-len({r['hydrolakes']for r in a+p}))))
 blocks=[]
 for h in LEADS:
  for part in ['time','geo']:
   a=[r for r in rows if int(r['lead'])==h and r['split']==part]
   p=new[h,part]
   for tile_code in sorted({r['tile'] for r in a+p}):
    x=[r for r in a if r['tile']==tile_code];op=[r for r in p if r['tile']==tile_code]
    blocks.append(dict(lead=h,split=part,tile=tile_code,verified=len(x),verified_ids=' '.join(sorted({r['hydrolakes'] for r in x},key=int)),
       prospective=len(op),prospective_ids=' '.join(sorted({r['hydrolakes'] for r in op},key=int)),
       ranks=' '.join(sorted({r['rank']for r in op},key=int))))
 summary=dict(snapshot=tag,older_sha256=digest,older_scene_files=len(earlier['files']),first_local_date=min(iso(min(s))for s in dates.values() if s),
   max_days_entire_series=max(map(len,dates.values())),max_older_at_issue=max(r['earlier_dates_upper_bound']for r in upper),
   max_older_in_season=max(r['seasonal_upper_bound']for r in upper),historical_threshold_possible=False,
   same_platform_selected=same_as_selected,same_platform_possible=same,
   same_day_dual_s3_rows=len(sensor_overlap),same_day_dual_s3_lakes=len({r['hydrolakes'] for r in sensor_overlap}),
   same_day_absolute_median_mg_m3=statistics.median(r['absolute_difference']for r in sensor_overlap)if sensor_overlap else None,
   queue_reconciliation=status,queue_processed_scenes=len({r['scene']for r in rr}&nowkeys))
 save_csv(fpath('support-bounds',v,where),upper)
 save_csv(fpath('dual-platform',v,where),sensor_overlap,'hydrolakes date version grid_sha256 scene_a scene_b a_mg_m3 b_mg_m3 absolute_difference a_n b_n total'.split())
 save_csv(fpath('capacity',v,where),matrix);save_csv(fpath('blocks',v,where),blocks)
 save_json(fpath('support',v,where,'json'),summary)
 print(summary)
if __name__=='__main__':analyse(safe(sys.argv[1]),safe(sys.argv[2]))
