"""Frozen operational diagnostics and matched single-overpass changes. No service imports or writes."""
from pathlib import Path
import runpy
def module(key):return runpy.run_path(str(Path(__file__).with_name('AlgaDoc-'+key+'.py')))
cap=module('capture-v3');old=module('windows-v2')
globals().update({k:v for k,v in old.items() if not k.startswith('_')})
def out(name,tag,ext='csv',directory=HERE):return directory/('AlgaDoc-'+name+'-'+safe(tag)+'.'+ext)
def products(d,z,v,where):
 support=json.loads(z.read('support.json'));D=day(support['issued'])
 rows=list(csv.DictReader(io.StringIO(z.read('outlook.csv').decode('utf-8-sig'))))
 obs=json.loads(gzip.decompress(z.read('observation-index.json.gz')))
 rel=json.loads(z.read('relative.json'));history=json.loads(gzip.decompress(z.read('relative-history.json.gz')))
 trans=json.loads(z.read('transfer.json'));gate={};issue=[]
 assert D==day(d['as_of'][:10])
 for h in ('14','30'):
  transfer=trans[h]['olci']
  failed=[k for k in ['development','test','geographic'] if not ((s:=transfer.get(k)) and s['lakes']>=15 and s['lake_dates']>=60 and s['brier']<min(s['season_brier'],s['control_brier']))]
  a=Counter();funnel=Counter()
  for r in rows:
   key=r['hydrolakes'];p=r['product'+h];mode=r['mode'+h]
   x=obs.get(key,{}).get('olci',{})
   tails=x.get('tail',[]) or ([x['latest']] if 'latest' in x else [])
   recent=[q for q in tails if 0<=D-day(q[0])<=30]
   delayed=[q for q in recent if day(q[0])<=D-3]
   valid=[q for q in delayed if q[1]>=max(3,.25*q[2]) and .01<=q[3]<=300]
   xs={t for t,val in history.get(key,[]) if day(t)<D-30}
   xs.update(q[0]for q in tails if day(q[0])<D-30 and q[1]>=max(3,.25*q[2]) and .01<=q[3]<=300)
   status=r['status'+h]
   a.update(dict(ids=1,any_olci=int(bool(x)),recent=int(bool(recent)),after_lag=int(bool(delayed)),quality=int(bool(valid)),ok=int(status=='ok'),
    cci=int(p=='Lakes_cci'),cci_recent=int(p=='Lakes_cci'and bool(recent)),cci_delayed=int(p=='Lakes_cci'and bool(delayed)),
    cci_eligible=int(p=='Lakes_cci'and bool(valid)),cci_relative_support=int(p=='Lakes_cci'and bool(valid) and len(xs)>=3),
    water_used=int(mode in ('olci','aqua','glcd','recent'))))
   reason=next((k for k,flag in [('no_olci',not x),('older_than_30',not recent),('processing_lag',not delayed),('quality',not valid),
     (status,status!='ok'),('other_target',p!='Lakes_cci'),('direct_water',mode in ('olci','aqua','glcd','recent')),
     ('validation_failed',not transfer['enabled'] and not rel[h]['enabled'])] if flag),'review')
   funnel[reason]+=1
   if recent:issue.append(dict(hydrolakes=key,issue=iso(D),lead=h,status=status,product=p,mode=mode,last_raw=recent[-1][0],
    last_usable=valid[-1][0]if valid else '',relative_prior_days=len(xs),reason=reason))
  assert a['ok']==support['counts'][h+'_ok'] and a['cci']==support['counts'][h+'_Lakes_cci']
  gate[h]=dict(counts=dict(a),exclusive_reasons=funnel,transfer_failed=failed,transfer_enabled=transfer['enabled'],
    geographic_brier={k:transfer['geographic'][k] for k in ('brier','control_brier','season_brier')},relative_enabled=rel[h]['enabled'],
    relative_coefficient=rel[h]['coefficient'])
 save_csv(out('water-gates',v,directory=where),issue)
 return dict(issued=iso(D),published=support['counts'],gates=gate)
def fields(z):
 counts=Counter();available=defaultdict(list);raw=defaultdict(set);sources=Counter();timely=set()
 with zipfile.ZipFile(io.BytesIO(z.read('field-samples.zip'))) as data:
  for i in data.namelist():
   for r in json.loads(data.read(i)):
    if r['metric']!='chlorophyll':continue
    counts['total']+=1;sources[r['source']]+=1
    if r.get('station_kind')=='station_center_only':counts['centre_only']+=1;continue
    counts['actual_site']+=1
    if not r.get('station') or r['unit']not in ('µg/L','mg/m³'):continue
    ident=(i,r['station'],r['source'],r['method'],r['unit'],r['sampling'],r['depth_top_m'],r['depth_bottom_m'])
    t=day(r['date']);raw[ident].add(t)
    if r.get('available_utc'):counts['dated_publication']+=1
    ready=r.get('available_utc')or r.get('observed_by_utc')
    if not ready:counts['no_timestamp']+=1;continue
    release=dt.datetime.fromisoformat(ready)
    assert release.tzinfo is not None
    k=max(t+3,release.astimezone(dt.timezone.utc).date().toordinal()+1)
    if k>t+30:counts['late_by_30_days']+=1;continue
    counts['potentially_timely']+=1;timely.add(i);available[ident].append((t,k))
 result={}
 for h in LEADS:
  possible=set();on_time=set()
  for idx,dates in raw.items():
   for y in dates:
    t=sunday(y-h)
    if any(t-30<=x<=t-3 for x in dates):possible.add((idx,t))
    if any(t-30<=x<=t-3 and ready<=t for x,ready in available[idx]):on_time.add((idx,t))
  result[h]=dict(date_only_upper=len(possible),as_of_upper=len(on_time))
 return dict(counts=counts,sources=sources,timely_lakes=len(timely),windows=result)
def feed(d,z):
 early=json.loads(z.read('earlier'))
 sources={**early['rows'],**d['rows']};catalogue={**early['cat'],**d['catalogue']}
 grids=slices(d)
 for key,rec in d.get('legacy',{}).items():
  label,n=key.split('-');grids.setdefault((label,int(n)),rec['hashes'])
 cut=day(d['as_of'][:10])
 flags=Counter();states=defaultdict(lambda:defaultdict(set));bank=defaultdict(list)
 for path,o in sorted(sources.items()):
  key=o['scene'];date=day(o['date']);size=o['point_version']
  label='supplement'if path.startswith('supplement') else 'primary' if o.get('priority')=='paired future window' else 'base'
  cat=catalogue.get(key);geometry=grids.get((label,size),{})
  for i,r in o['values'].items():
   flags['raw']+=1;states[i][date].add('raw')
   if not quality(r):flags['quality']+=1;continue
   states[i][date].add('quality')
   if not cat or key in d['ambiguous'] or day(cat[0])!=date or cat[2]not in ('NT_002','NT_003','NT_004') or day(cat[1])<date:
    flags['unknown_processing']+=1;continue
   ready=max(date+3,day(cat[1])+1)
   if ready>cut:flags['delay']+=1;continue
   states[i][date].add('ready')
   g=geometry.get(i)
   if not g or i not in o['checked'] or d['point_hash']['primary'].get(i,g)!=g or len(d['point_grids'][g])!=r[1]:
    flags['grid_mismatch']+=1;continue
   states[i][date].add('grid')
   bank[i].append(Obs(i,date,ready,cat[2],g,r[0],r[1],r[2],key,path.split('/')[0],size,True))
   flags['accepted']+=1
 assert flags['raw']==sum(flags.values())-flags['raw']
 return states,bank,flags
def order(o):return (-o.date,-o.n,o.key,o.source)
def single(d,z,v,where):
 cut=day(d['as_of'][:10]);states,bank,flags=feed(d,z)
 rows=[];gates=defaultdict(Counter);tally=Counter();prev_dates=[]
 current=Counter()
 for i,events in sorted(bank.items(),key=lambda item:int(item[0])):
  dates=sorted({s for event in events for s in range(sunday(event.ready+6),min(event.date+30,cut)+1,7)})
  for t in [cut,*[a for a in dates if a<cut]]:
   inputs=sorted((o for o in events if o.ready<=t and t-30<=o.date<=t-3),key=order)
   if not inputs:continue
   x=inputs[0];b,geo,country=group(d,i,x.grid)
   compatible=[a for a in events if a.grid==x.grid and a.ver==x.ver and a.key[:3]==x.key[:3]]
   history={a.date for a in compatible if a.ready<=t and a.date<t-30}
   if t==cut:
    current['timely_quality']+=1
    if history:current['any_older_same_platform']+=1
    if len(history)>=3:current['three_older_same_platform']+=1
    if len(history)>=60:current['sixty_older_same_platform']+=1
    continue
   for h in LEADS:
    if t>=FIRST:part=partition(t,h,geo)
    else:part='fit' if not geo and t+h+6<day('2024-01-01') else 'excluded'
    bucket=('post2022'if t>=FIRST else 'earlier',h,part)
    outc=gates[bucket]; outc['available_inputs']+=1
    if t+h+9>cut:outc['unfinished']+=1;continue
    ds=set(range(t+h,t+h+7));possible=set().union(*(states[i].get(a,set())for a in ds))
    exit_reason=next((r for k,r in [('raw','no_target'),('quality','target_quality'),('ready','target_processing_unverified'),('grid','target_grid_unknown')] if k not in possible),None)
    if exit_reason:outc[exit_reason]+=1;continue
    target=[a for a in events if a.date in ds and a.grid==x.grid and a.ver==x.ver]
    if not target:outc['version_or_grid']+=1;continue
    same=[a for a in target if a.key[:3]==x.key[:3]]
    if not same:outc['different_satellite']+=1;continue
    y=min(same,key=lambda a:(abs(a.date-t-h-3),a.date,-a.n,a.key,a.source))
    outc['one_overpass_pair']+=1
    old=[u for u in history if iso(u)[:4]<iso(t)[:4] and abs(((u-(t+h+3)+182.62125)%365.2425)-182.62125)<=28]
    years=len({iso(u)[:4] for u in old})
    eligible=len(history)>=60 and max(history)-min(history)>=730 and len(old)>=12 and years>=2
    tally['strict_seasonal']+=int(eligible)
    rows.append(dict(hydrolakes=i,country=country,tile=b,held=geo,split=part,issue=iso(t),lead=h,version=x.ver,platform=x.key[:3],
     grid_sha256=x.grid,input_date=iso(x.date),input_ready=iso(x.ready),input_scene=x.key,input_mg_m3=x.chl,input_n=x.n,total=x.total,
     target_date=iso(y.date),actual_lead=y.date-t,target_ready=iso(y.ready),target_scene=y.key,target_mg_m3=y.chl,target_n=y.n,
     change_mg_m3=round(y.chl-x.chl,6),previous=len(history),prior_season_dates=len(old),prior_season_years=years,
     season_ok=int(eligible),target_days_available=len({u.date for u in same})))
 fields='available_inputs unfinished no_target target_quality target_processing_unverified target_grid_unknown version_or_grid different_satellite one_overpass_pair'.split()
 audit=[]
 for key,stats in sorted(gates.items()):
  assert stats['available_inputs']==sum(stats[k] for k in fields[1:])
  audit.append(dict(period=key[0],lead=key[1],split=key[2],**{k:stats[k]for k in fields}))
 save_csv(out('pair-filters',v,directory=where),audit)
 save_csv(out('overpass-changes',v,directory=where),rows)
 deficits=[]
 for h in LEADS:
  for version in ['all','NT_002','NT_003','NT_004']:
   for part in ['fit','dev','time','geo']:
    a=[r for r in rows if r['lead']==h and r['split']==part and (version=='all'or r['version']==version)]
    n=250 if part=='fit' else 100;lakes=len({r['hydrolakes']for r in a});dates=len({(r['hydrolakes'],r['input_date']) for r in a})
    deficits.append(dict(lead=h,version=version,split=part,minimum=n,paired=len(a),missing_pairs=max(0,n-len(a)),lakes=lakes,
     missing_lakes=max(0,20-lakes),issues=len({r['issue']for r in a}),lake_inputs=dates,missing_inputs=max(0,60-dates)if part!='fit'else '',
     matched=sum(r['season_ok']for r in a),missing_matched=max(0,n-sum(r['season_ok']for r in a))))
 save_csv(out('change-deficits',v,directory=where),deficits)
 return dict(raw_quality=flags,at_cutoff=current,one_overpass=len(rows),lakes=len({r['hydrolakes'] for r in rows}),
  by_lead={h:dict(n=sum(r['lead']==h for r in rows),lakes=len({r['hydrolakes'] for r in rows if r['lead']==h}),
   post2022=sum(r['lead']==h and day(r['issue'])>=FIRST for r in rows))for h in LEADS},
  earlier=sum(day(r['issue'])<FIRST for r in rows),matched=tally['strict_seasonal'],
  max_days_prior=max(r['previous'] for r in rows),max_seasonal=max(r['prior_season_dates'] for r in rows),
  missing_by_stage={h:dict(sum((c for k,c in gates.items()if k[0]=='post2022'and k[1]==h),Counter()))for h in LEADS},
  fit_eligible=any(all(a['missing_matched']==0 and a['missing_lakes']==0 and not a['missing_inputs']for a in deficits if a['lead']==h and a['version']==ver)
      for h in LEADS for ver in ('NT_002','NT_003','NT_004')))
def run(tag,v,where=HERE):
 d=read(snapshot(tag))
 with zipfile.ZipFile(cap['archive'](tag))as z:
  m=json.loads(z.read('manifest'))
  assert m['olci_sha256']==sha(snapshot(tag).read_bytes())
  summary=dict(snapshot=tag,asof=d['as_of'],extra_sha256=sha(cap['archive'](tag).read_bytes()),source_sha256=m['olci_sha256'],
   production=products(d,z,v,where),field=fields(z),change=single(d,z,v,where),enabled=False)
 save_json(out('independent',v,'json',where),summary)
 print(summary['production']['gates']);print(summary['field']);print(summary['change'])
 return summary
if __name__=='__main__':run(safe(sys.argv[1]),safe(sys.argv[2]))
