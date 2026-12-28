"""AlgaDoc. A separate Sentinel-2 cohort covering unprocessed HydroLAKES sites.
Use the same serial network lock and validation as stage four. Leave baseline files unchanged.
"""
import datetime as dt
import importlib
import json
import shutil
from types import SimpleNamespace
from pathlib import Path

q=importlib.import_module('AlgaDoc-queue')
op=q.op
t=q.transport
root=op.CACHE/'AlgaDoc-extension'
source=q.PLAN
statefile=root/'AlgaDoc-selection.json'
ledger=root/'AlgaDoc-transfer.json'
stop=dt.datetime(2026,12,28,3,43,tzinfo=dt.timezone.utc)


def select():
    baseline=json.loads(source.read_bytes())
    extra=json.loads((op.CACHE/'AlgaDoc-stage2/AlgaDoc-observation-jobs.json').read_bytes())
    unavailable=set(op.discover())|q.excluded()|set(extra['order'])|set(map(int,baseline['state']))
    # Round-robin across countries within the existing order. Skip already queued and active IDs.
    seen={}
    order=[]
    for i in baseline['order']:
        target=baseline['targets'][str(i)]
        if i in unavailable or not target.get('country'):continue
        country=target['country']
        order.append((seen.get(country,0),len(order),i))
        seen[country]=seen.get(country,0)+1
    ids=[i for a,b,i in sorted(order)[:200]]
    return dict(as_of=baseline['as_of'],base_sha256=op.digest(source.read_bytes()),order=ids,
                targets={str(i):baseline['targets'][str(i)] for i in ids},state={})


class Guard(t.Network):
    def fetch(self,*args,**kwargs):
        if dt.datetime.now(dt.timezone.utc)>=stop:raise t.Limit('end of window')
        if shutil.disk_usage(root).free<5*1024**3:raise t.Limit('disk space')
        return super().fetch(*args,**kwargs)


def run():
    root.mkdir(parents=True,exist_ok=True)
    q.PLAN=statefile
    q.base=lambda i:root/'lakes'/str(i)
    t.LEDGER=ledger
    net=Guard(allowance=650_000_000)
    try:
        if not statefile.exists():
            q.save(statefile,select())
        plan=json.loads(statefile.read_bytes())
        assert op.digest(source.read_bytes())==plan['base_sha256']
        print('New cohort',len(plan['order']),len({v['country'] for v in plan['targets'].values()}),flush=True)
        q.run(net,SimpleNamespace(limit=200,recent=3,years=3,per_year=1,max_degraded=.05,retry=False))
        print(net.stats,flush=True)
    finally:
        net.close()


if __name__=='__main__':run()
