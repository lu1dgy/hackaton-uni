"""Compute common irrigation deadlines on paired Maumelle events. No site schedule is known."""
import csv,gzip,json,sys,importlib
from pathlib import Path
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
m=importlib.import_module('AlgaDoc-intake')
hour=timedelta(hours=1)
UTC=timezone.utc
def iso(d):return d.isoformat().replace('+00:00','Z')


def calendar(available,zone):
    # Reference implementation, construct a local time from a date, fold 0 only.
    d=available.astimezone(zone).date()
    answers=[]
    for h in range(24):
        for delta in range(3):
            local=datetime.combine(d+timedelta(days=delta),datetime.min.time(),tzinfo=zone).replace(hour=h,fold=0)
            utc=local.astimezone(UTC)
            if utc>=available and utc.astimezone(zone).hour==h:
                answers.append(utc)
                break
        else:raise AssertionError('unresolved local deadline')
    # Independent check from an enumeration of successive real instants.
    samples={}
    for i in range(54):
        u=available+i*hour
        local=u.astimezone(zone)
        if local.fold==0:samples.setdefault(local.hour,u)
    assert answers==[samples[h] for h in range(24)]
    return answers


def classify(pairs,slot,minutes):
    counts=[0,0,0,0]
    for p in pairs:
        limit=p['deadlines'][slot]
        rr=p['requested']+timedelta(minutes=minutes)<=limit
        routine=p['routine']+timedelta(minutes=minutes)<=limit
        counts[0 if rr and routine else 1 if rr else 2 if routine else 3]+=1
    assert sum(counts)==len(pairs)
    return counts


def build():
    frozen=json.loads((HERE/'AlgaDoc-intake.json').read_text())
    values,meta=m.read()
    key=frozen['primary']
    v=values[key]
    s=frozen['sites'][key]
    zone=ZoneInfo(s['timezone'])
    assert m.sha(HERE/'AlgaDoc-intake.py')==frozen['code_sha256'] and meta['sha256']==frozen['input_sha256']
    with gzip.open(m.H/'AlgaDoc-intake.csv.gz','rt') as f:
        obs={datetime.fromisoformat(r['utc']):float(r['rfu']) for r in csv.DictReader(f) if r['series']==key}
    q=s['p80']
    original=m.detect(v,q,m.year(s['reference']+1))
    # Audit every request, including those that lacked confirmation.
    pos=[]
    for t,x in sorted(obs.items()):
        if t.year<=s['reference'] or x<=q or obs.get(t+hour,-1)<=q:continue
        if all(obs.get(t-k*hour,float('inf'))<=q for k in range(1,7)):
            last=obs.get(t+2*hour)
            pos.append((m.index(t),'unknown' if last is None else 'confirmed' if last>q else 'false'))
    assert pos==original and len(pos)==s['requests']
    result=dict(schema='AlgaDoc-schedule/1',source=s['url'],site=s['name'],series=key,timezone=s['timezone'],
                protocol_sha256=m.sha(HERE/'AlgaDoc-irrigation-time.md'),evaluator_sha256=frozen['code_sha256'],
                input_sha256=meta['sha256'],script_sha256=m.sha(Path(__file__)),simulated=True,
                categories=['both','request_only','routine_only','neither'],cases={})
    for lag in (1,6):
        items=result['cases'][str(lag)]={}
        rows=[m.stamp(i) for i,status in original if status=='confirmed']
        deadlines={t:calendar(t+lag*hour,zone) for t in rows}
        for label in list(range(24))+['four']:
            shifts={label} if label!='four' else {1,7,13,19}
            stats,events=m.compare(v,q,original,zone,lag,shifts)
            ref=s['lag_'+str(lag)]
            assert stats==(ref['four'] if label=='four' else ref['by_hour'][label])
            pairs=[]
            for event in events:
                t=datetime.fromisoformat(event['start_utc'])
                instant=t+lag*hour
                review=instant
                while review.astimezone(zone).hour not in shifts:review+=hour
                assert iso(review)==event['scheduled_review_utc']
                assert iso(instant+hour)==event['review_request_utc']
                check=t
                outcome='paired'
                while check<=review-lag*hour:
                    if check not in obs:
                        outcome='unknown'
                        break
                    if obs[check]<=q:
                        outcome='returned_below'
                        break
                    check+=hour
                assert event['outcome']==outcome
                if outcome=='paired':
                    pairs.append(dict(start=t,requested=instant+hour,routine=review,deadlines=deadlines[t]))
            assert len(pairs)==stats['pairs']
            counts=[classify(pairs,h,120) for h in range(24)]
            def slots(p):
                # Offsets are in minutes from onset UTC, never wall-clock differences.
                offset=lambda t:int((t-p['start']).total_seconds()//60)
                return [iso(p['start']),offset(p['requested']),offset(p['routine']),[offset(u) for u in p['deadlines']]]
            items[str(label)]=dict(pairs=[slots(p) for p in pairs],at_120_minutes=counts)
            if label in (7,'four'):print(lag,label,counts[8],len(pairs),flush=True)
    dest=HERE.parents[1]/'design/globe/assets/AlgaDoc-schedule.json'
    dest.write_text(json.dumps(result,allow_nan=False,separators=(',',':'))+'\n')


if __name__=='__main__':build()
