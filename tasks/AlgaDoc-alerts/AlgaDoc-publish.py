"""Verify the intake comparison independently, then make a compact operator data file."""
from pathlib import Path
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from statistics import median
import csv,gzip,hashlib,json

HERE=Path(__file__).resolve().parent
ASSETS=HERE.parents[1]/'design/globe/assets'
SOURCE=HERE.parent/'AlgaDoc-optical/AlgaDoc-hourly'
digest=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()


def verify(report):
    values=SOURCE/'AlgaDoc-intake.csv.gz'
    assert digest(values)==report['input_sha256']
    assert digest(HERE/'AlgaDoc-intake.py')==report['code_sha256']
    assert digest(HERE/'AlgaDoc-intake-protocol.md')==report['protocol_sha256']
    site=report['sites'][report['primary']]
    zone=ZoneInfo(site['timezone'])
    with gzip.open(values,'rt')as f:
        data={datetime.fromisoformat(r['utc']):float(r['rfu']) for r in csv.DictReader(f) if r['series']==report['primary']}
    year=site['reference']
    ref=sorted(v for t,v in data.items() if t.year==year)
    rank=.8*(len(ref)-1)
    idx=int(rank)
    level=ref[idx]+(rank-idx)*(ref[idx+1]-ref[idx])
    assert abs(level-site['p80'])<1e-10
    h=timedelta(hours=1)
    events=[]
    false=unknown=0
    for t in sorted(data):
        if t.year<=year or data[t]<=level:continue
        if not all(t-n*h in data and data[t-n*h]<=level for n in range(1,7)):continue
        if t+h not in data or data[t+h]<=level:continue
        if t+2*h not in data:unknown+=1
        elif data[t+2*h]<=level:false+=1
        else:events.append(t)
    assert (len(events),false,unknown)==(site['confirmed'],site['false_requests'],site['unverified'])
    assert events==[datetime.fromisoformat(row['start_utc'])for row in site['events']]
    for delay in [1,6]:
        targets=site['lag_'+str(delay)]
        for name,slots in [('daily',[7]),('four',[1,7,13,19])]:
            diffs=[]
            for t in events:
                x=t
                while x in data and data[x]>level:
                    if (x+delay*h).astimezone(zone).hour in slots:
                        diffs.append((x-t-h).total_seconds()/60)
                        break
                    x+=h
            summary=targets[name]
            assert summary['pairs']==len(diffs) and summary['median_minutes']==median(diffs)
            assert summary['enough_for_two_hours']==sum(n>=120 for n in diffs)
            assert summary['earlier']==sum(n>0 for n in diffs)
            assert summary['pairs']+summary['returned_below']+summary['unknown']==len(events)


def run():
    timing=json.loads((HERE/'AlgaDoc-intake.json').read_text())
    verify(timing)
    data=json.loads((HERE/'AlgaDoc-extended.json').read_text())
    assert digest(HERE/'AlgaDoc-hourly.py')==data['script_sha256']
    assert data['live'] is False and data['extended']
    summary=[]
    for group in data['records']:
        for year,score in group['years'].items():
            assert not score['events_outside_model']
            for name,s in score['combined'].items():
                assert s['detected']+s['missed']==s['events']
                assert s['detected']+s['false_alerts']+s['unverified']==s['alerts']
                summary.append(dict(year=year,lead=group['lead'],model=name,lag=group['lag'],sites=len(score['sites']),
                                   **{k:s[k]for k in ('events','detected','missed','false_alerts','unverified','precision','median_hours','brier')}))
    path=ASSETS/'AlgaDoc-intake.json'
    path.write_text(json.dumps(dict(timing=timing,hourly=summary),ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n')
    print('Verified all scheduled comparisons at the intake and',len(summary),'hourly evaluations')


if __name__=='__main__':run()
