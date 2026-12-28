"""AlgaDoc. Dated Sentinel-2 acquisition on field days using the original queue lock."""
import argparse
import collections
import datetime as dt
import fcntl
import gzip
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import requests

sys.dont_write_bytecode=True
s=importlib.import_module('AlgaDoc-stations')
q,t,op=s.q,s.t,s.op
check,save,DAY=op.check,op.save,op.DAY
W=s.WORK
PLAN=W/'AlgaDoc-observation-jobs.json'
STATIONS=W/'AlgaDoc-stations.json.gz'
TRAFFIC=W/'AlgaDoc-station-transfer.json'
BRIDGE=W/'AlgaDoc-transfer-status.json'
PAUSE=op.CACHE/'AlgaDoc-pause'
LOCK=op.CACHE/'AlgaDoc-worker.lock'
AUTO_ARGS=['run','--limit','100','--recent','5','--years','3','--max-degraded','0.05','--mb','575']
AUTO_CAP=58517934+575_000_000
STOP=dt.datetime(2026,12,28,4,50,tzinfo=s.UTC)
# Deliberately stratified pilot. Expansion below is driven by date gaps and geography.
PILOT=[14765,1426357,1144,812,169986,1416,1426401,12329,8978,1358267,1146,1060345,
       140768,1350,1426349,1358438,12632,9443,1426353,1355379,12732,9432,12241,12603]


def base(i):
    return W/'lakes'/str(i)


def read(path):
    return json.loads(path.read_bytes())


def status(**updates):
    a=read(BRIDGE) if BRIDGE.exists() else {}
    a.update(updates,updated_utc=s.now().isoformat())
    save(BRIDGE,a)


def blocklist(auto):
    # Never duplicate either atlas process, the suspended batch, or an existing grid.
    return set(q.RESERVED)|set(auto['order'][:110])|set(op.discover())|q.excluded()


def prepare(count):
    snapshot=read(q.PLAN)
    blocked=blocklist(snapshot)
    data=json.loads(gzip.decompress(STATIONS.read_bytes()))
    groups=collections.defaultdict(list)
    for r in data['rows']:
        i=r['hydrolakes']
        if i not in blocked and not r['glcd_pm1'] and not r['olci_pm1']:
            groups[i].append(r)
    by={r['hydrolakes']:r for r in data['summary']}
    auto=op.digest(op.pack(snapshot['order']))
    eligible=[i for i in PILOT if i in groups]
    other=[i for i in groups if i not in eligible]
    other.sort(key=lambda i:(-by[i]['without_both_pm1'],-by[i]['stations'],i))
    order=(eligible+other)[:count]
    plan=dict(as_of=str(s.now().date()),order=order,blocked=sorted(blocked),
              auto_order_sha256=auto,stations_sha256=op.digest(STATIONS.read_bytes()),
              state={},targets={})
    for i in order:
        rows=groups[i]
        if s.lake_path(i).exists():
            feature=read(s.lake_path(i))
            g,desc=op.geometry(i,feature)
            check(s.contains(feature,[(r['lon'],r['lat'])for r in rows]).all(),'station_link')
        days=collections.defaultdict(set)
        for r in rows:
            days[r['date']].add(r['station'])
        plan['targets'][str(i)]=dict(country=rows[0]['country'],dataset=rows[0]['dataset'],
                                     dates={d:len(v)for d,v in sorted(days.items())})
    check(len(plan['targets'])==len(order) and not blocked.intersection(order),'plan_overlap')
    save(PLAN,plan)
    print('Prepared',order,flush=True)


class StationNetwork(t.Network):
    """One inherited file lock. Separate budget, shared verified immutable byte ranges."""
    def __init__(self,lock,mb):
        self.lock=lock
        self.http=requests.Session()
        self.http.headers.update({'Accept-Encoding':'identity','User-Agent':'AlgaDoc-optical/2.0'})
        t.LEDGER=TRAFFIC
        self.stats=read(TRAFFIC) if TRAFFIC.exists() else dict(charged=0,received=0,requests=0)
        self.cap=min(945_000_000,self.stats['charged']+int(mb*1e6))

    def fetch(self,*a,**kw):
        if s.now()>=STOP or (W/'AlgaDoc-stop').exists():
            raise t.Limit('campaign_stop')
        # Leave a quiet interval between requests. GDAL works on local sparse files only.
        time.sleep(.6)
        for n in range(2):
            try:
                return super().fetch(*a,**kw)
            except t.Limit:
                raise
            except (requests.ConnectionError,requests.Timeout,requests.exceptions.ChunkedEncodingError,
                    requests.packages.urllib3.exceptions.ReadTimeoutError,requests.packages.urllib3.exceptions.ProtocolError):
                if n:raise
                time.sleep(2)
                self.http.close()
                self.http=requests.Session()
                self.http.headers.update({'Accept-Encoding':'identity','User-Agent':'AlgaDoc-optical/2.0'})


def geometry(net,i,records):
    dest=base(i)/'AlgaDoc-polygon.json'
    feature=read(dest) if dest.exists() else read(s.lake_path(i)) if s.lake_path(i).exists() else net.polygon(i)
    g,desc=op.geometry(i,feature)
    keep=s.contains(feature,[(r['lon'],r['lat']) for r in records])
    check(keep.any(),'no_station_inside_full_polygon')
    if not dest.exists():save(dest,feature)
    return g,{r['date'] for r,k in zip(records,keep) if k and not r['glcd_pm1'] and not r['olci_pm1']}


def catalogue(net,g,lo,hi,cutoff,state):
    key=str(lo)+'/'+str(hi)
    obj=net.search(g,lo,hi,limit=80)
    rec=state.setdefault('search',{}).setdefault(key,dict(matched=obj.get('numberMatched'),
                     returned=len(obj['features']),excluded={},accepted={}))
    groups=collections.defaultdict(list)
    for item in obj['features']:
        try:
            day,area=q.usable(item,g,lo,hi,cutoff,.05)
            check(dt.datetime.fromisoformat(item['properties']['created'])<=s.now(),'published_later')
            groups[day].append((area,item))
            rec['accepted'][item['id']]=day
        except (KeyError,ValueError) as exc:
            rec['excluded'][item['id']]=str(exc)
    return groups


def periods(target,dates):
    # Select observation-dense campaigns, then other years. No concentration as a filter.
    available=set(map(DAY,dates))
    while available:
        def score(day):
            near=[v for v in available if abs((day-v).days)<=35]
            season=1 if target['country'] not in ('Finland','Italy','United States') or 5<=day.month<=9 else 0
            return season,len(near),sum(target['dates'][str(v)]for v in near),day.year,-abs(day.month-7)
        center=max(sorted(available),key=score)
        covered={d for d in available if abs((d-center).days)<=35}
        available-=covered
        yield min(covered)-dt.timedelta(days=1),max(covered)+dt.timedelta(days=1)


def options(groups,dates,target,only=True,center=None):
    def priority(d):
        distance=min((abs((DAY(d)-DAY(v)).days)for v in dates),default=999)
        n=max((target['dates'][v] for v in dates if abs((DAY(d)-DAY(v)).days)==distance),default=0)
        area,item=max(groups[d],key=lambda z:z[0])
        clouds=item['properties']['eo:cloud_cover']
        if center is None:
            return (distance,clouds>45,area<.4,-n,clouds,-DAY(d).toordinal())
        return (distance>1,distance!=0,clouds>45,area<.4,
                abs((DAY(d)-center).days)/3+clouds/6,-n)
    return [d for d in sorted(groups,key=priority) if not only or priority(d)[0]<=1]


def acquire(net,g,groups,order,need,tries,state,plan,window):
    taken=0
    n=0
    for d in order:
        if d in state['good']:
            taken+=1
        elif d not in state['bad']:
            if n>=tries:break
            n+=1
            try:
                f=q.mosaic(net,g,d,groups[d],DAY(plan['as_of']),.05)
                state['good'][d]=dict(coverage=round(f[3],7),scenes=f[4],window=window)
                taken+=1
            except ValueError as exc:
                if str(exc) not in ('few_cells','low_area'):raise
                state['bad'][d]=str(exc)
            save(PLAN,plan)
            print(g['id'],window,d,state['good'].get(d,state['bad'].get(d)),net.stats,flush=True)
        if taken>=need:break
    return taken


def work(net,plan,i,job,rows):
    state=plan['state'].setdefault(str(i),dict(good={},bad={},completed=[]))
    if job in state['completed']:return
    target=plan['targets'][str(i)]
    cutoff=DAY(plan['as_of'])
    g,dates=geometry(net,i,rows)
    state.update(grid_sha256=g['grid_id'],resolution_m=t.resolution(g),inside_dates=sorted(dates))
    if job=='match':
        for j,(lo,hi) in enumerate(periods(target,dates)):
            if j>=5:break
            groups=catalogue(net,g,lo,hi,cutoff,state)
            order=options(groups,dates,target)
            if acquire(net,g,groups,order,1,3,state,plan,job):
                break
        if not state['good']:state['gap']='no_usable_match'
    elif state['good']:
        anchor=max(DAY(d)for d in state['good'] if state['good'][d]['window']=='match')
        if job=='recent':
            lo=anchor-dt.timedelta(days=45)
            hi=anchor-dt.timedelta(days=1)
            groups=catalogue(net,g,lo,hi,cutoff,state)
            order=options(groups,dates,target,False,anchor)
            acquire(net,g,groups,order,2,5,state,plan,job)
        if job=='past' and any(0<(anchor-DAY(d)).days<=45 for d in state['good']):
            for age in (1,2,3):
                center=op.anniversary(anchor,age)
                groups=catalogue(net,g,center-dt.timedelta(days=30),center+dt.timedelta(days=30),cutoff,state)
                order=options(groups,dates,target,False,center)
                acquire(net,g,groups,order,1,3,state,plan,job)
                if len([d for d in state['good'] if state['good'][d]['window']=='past'])>=2:break
        if job=='extra':
            for j,(lo,hi) in enumerate(periods(target,dates)):
                if j>=3:break
                groups=catalogue(net,g,lo,hi,cutoff,state)
                order=[d for d in options(groups,dates,target) if d not in state['good'] and
                       0<(anchor-DAY(d)).days]
                if acquire(net,g,groups,order,1,2,state,plan,job):break
    state['completed'].append(job)
    save(PLAN,plan)


def campaign(net,plan):
    by=collections.defaultdict(list)
    check(op.digest(STATIONS.read_bytes())==plan['stations_sha256'],'station_revision')
    for r in json.loads(gzip.decompress(STATIONS.read_bytes()))['rows']:
        by[r['hydrolakes']].append(r)
    blocked=blocklist(read(q.PLAN))
    check(not blocked.intersection(plan['order']),'campaign_overlap')
    # Redirect only this process's mosaic cache. The original plan stays untouched.
    q.base=base
    q.excluded=lambda:blocked
    for start in range(0,len(plan['order']),6):
        for stage in ('match','recent','past','extra'):
            for i in plan['order'][start:start+6]:
                if (W/'AlgaDoc-stop').exists() or s.now()>=STOP:
                    raise t.Limit('campaign_stop')
                try:
                    work(net,plan,i,stage,by[i])
                except t.Limit:
                    raise
                except Exception as exc:
                    st=plan['state'][str(i)]
                    st.setdefault('errors',[]).append([stage,type(exc).__name__,str(exc)[:140]])
                    save(PLAN,plan)
                    print(i,stage,'error',type(exc).__name__,str(exc)[:160],flush=True)
                    if isinstance(exc,requests.HTTPError) and exc.response.status_code==429:
                        raise t.Limit('service_throttle')
                print(i,stage,'done',len(plan['state'][str(i)]['good']),flush=True)


def fingerprint():
    return op.digest(op.pack(read(q.PLAN)['order']))


def active_owner():
    lines=subprocess.check_output(['ps','axww','-o','pid=,command='],text=True).splitlines()
    end='AlgaDoc-queue.py '+' '.join(AUTO_ARGS)
    return [int(r.split()[0]) for r in lines if r.rstrip().endswith(end) and '/Python ' in r]


def resume(plan):
    check(fingerprint()==plan['auto_order_sha256'],'saved_queue_changed')
    # Launch the exact original argv and preserve its already-spent portion of the budget.
    env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',TMPDIR=str(op.CACHE))
    runner=("import importlib,sys;sys.path.insert(0,"+repr(str(op.HERE))+");"
            "t=importlib.import_module('AlgaDoc-transport');t.LIMIT="+str(AUTO_CAP)+";"
            "sys.argv=sys.argv[1:];importlib.import_module('AlgaDoc-queue').main()")
    cmd=[sys.executable,'-Bu','-c',runner,str(op.HERE/'AlgaDoc-queue.py'),*AUTO_ARGS]
    log=W/'AlgaDoc-resumed.log'
    with log.open('ab') as output:
        proc=subprocess.Popen(cmd,env=env,cwd=op.ROOT,stdin=subprocess.DEVNULL,
                              stdout=output,stderr=subprocess.STDOUT,start_new_session=True)
    status(auto_status='restarted',auto_pid=proc.pid,resumed_utc=s.now().isoformat(),
           auto_cap=AUTO_CAP,auto_log=str(log),auto_command=AUTO_ARGS)


def transfer(args):
    plan=read(PLAN)
    check(plan['auto_order_sha256']==fingerprint(),'main_plan_changed')
    check(not blocklist(read(q.PLAN)).intersection(plan['order']),'duplicate_target')
    check(s.now()<STOP and not PAUSE.exists(),'paused_or_late')
    owner=active_owner()
    lock=LOCK.open('a')
    marked=False
    taken=False
    try:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            check(len(owner)==1 and args.takeover,'no_authorized_worker')
            status(auto_status='cooperative_pause_requested',previous_pid=owner[0],auto_cap=AUTO_CAP)
            with PAUSE.open('x') as f:
                f.write('AlgaDoc-stage2')
            marked=True
            fcntl.flock(lock,fcntl.LOCK_EX)
            taken=True
            while owner[0] in active_owner():
                time.sleep(.15)
            PAUSE.unlink()
            marked=False
            readback=read(q.PLAN)
            save(W/'AlgaDoc-suspended.json',readback)
            status(auto_status='paused',suspended_sha256=op.digest(q.PLAN.read_bytes()),
                   saved_order=plan['auto_order_sha256'],auto_spend=read(op.CACHE/'AlgaDoc-transfer.json'))
        net=StationNetwork(lock,args.mb)
        status(campaign_status='running',start_utc=s.now().isoformat(),worker=os.getpid())
        try:
            campaign(net,plan)
            status(campaign_status='finished')
        except t.Limit as exc:
            status(campaign_status=str(exc))
        except BaseException as exc:
            status(campaign_status='interrupted',error=type(exc).__name__)
            raise
        finally:
            net.http.close()
            status(campaign_spend=net.stats)
    finally:
        if marked and PAUSE.exists() and PAUSE.read_text()=='AlgaDoc-stage2':
            PAUSE.unlink()
        lock.close()
        if taken:
            resume(plan)


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--plan',type=int)
    ap.add_argument('--takeover',action='store_true')
    ap.add_argument('--mb',default=250,type=float)
    args=ap.parse_args()
    if args.plan:prepare(args.plan)
    else:transfer(args)
