"""AlgaDoc v3. V2 is immutable. Stage first in private cache, verify then rename."""
from pathlib import Path
from zoneinfo import ZoneInfo
import runpy,json,hashlib,datetime as dt,csv,sys,collections,math,os,gzip,zipfile,io
R=Path(__file__).resolve().parent
S=runpy.run_path(str(R/'AlgaDoc-stage.py'))
V=runpy.run_path(str(R/'AlgaDoc-v3-fetch.py'))
A=runpy.run_path(str(R/'AlgaDoc-v3-fi.py'))
F=runpy.run_path(str(R/'AlgaDoc-field.py'))
C=S['C'];read=S['read'];records=S['records'];path=V['path']
stats=F['stats'];sha=F['sha']
v2=R/'AlgaDoc-global'
base=json.loads((v2/'AlgaDoc-audit.json').read_bytes())
for rec in base['inputs']:
    assert rec['sha256']==records[rec['key']]['sha256']
    S['used'].add(rec['key'])
I=runpy.run_path(str(v2/'AlgaDoc-import.py'))
def swiss(old,partial=False):
    catalog=json.loads(read('swiss-datasets.json'))
    lib=json.loads(read('swiss-selection.json'))['licenses']
    assert any(x['id']==6 and x['name']=='MIT License'for x in lib)
    assert any(x['id']==809 and x['licenses_id']==6 and x['embargo']==0 for x in catalog)
    assert '46°30’0.819″ N' in read('ch-geo.html').decode()
    result=[]
    skips=collections.Counter()
    point=next(x for x in old if x['source_record'].startswith('2694617/'))
    assert point['station_kind']=='moored_profiler'
    seen={r['source_record'].split('/')[0]for r in old if r['source']==point['source']}
    selection=V['targets']()
    assert len(selection)==len({r['id'] for r in selection})==414
    for p in selection:
        n=p['id'];key='v3-ch-'+str(n)+'.csv'
        if key not in records:
            if not partial:raise FileNotFoundError(key)
            skips['pending']+=1;continue
        assert p['datasets_id']==809 and str(n) not in seen
        assert records[key]['url']=='https://api.datalakes-eawag.ch/download/csv/'+str(n)
        lines=list(csv.reader(read(key).decode('utf-8-sig').splitlines()))
        assert [lines[0][i]for i in (0,2,4)]==['Time (UTC)','Depth (m)','Chlorophyll A (mg m-3)']
        assert len(lines[0])==12 and all('Binary Error Mask' in name for name in lines[0][6:])
        usable=[]
        for line,r in enumerate(lines[1:],2):
            if not r or not r[2] or not r[4]or set(r[6:])!={'0'}:continue
            if 0<=float(r[2])<=2 and math.isfinite(float(r[4]))and float(r[4])>0:usable.append((line,r))
        if not usable:skips['no_usable_0_2m']+=1;continue
        i,r=min(usable,key=lambda b:float(b[1][2]))
        t=dt.datetime.fromisoformat(r[0])
        assert dt.datetime.fromisoformat(p['mindatetime'])<=t<=dt.datetime.fromisoformat(p['maxdatetime'])
        t=t.astimezone(ZoneInfo('Europe/Zurich'))
        rid=sha(('EPFL:809/'+str(n)+'/'+str(i)).encode())[:24]
        result.append(dict(point,id=rid,source_file=key,source_record=str(n)+'/'+str(i),date=str(t.date()),time_local=t.isoformat().split('T')[1],
            value=r[4],depth_top_m=r[2],observed_by_utc=records[key]['fetched_utc']))
    return result,skips
def natural(r):
    return tuple(r[k]for k in ('hylak_id','station','date','time_local','depth_top_m','depth_bottom_m','metric'))
def build(partial=False,publish=False):
    old=list(I['samples'](history=True));assert len(old)==35762
    orphan=list(I['read']('unlinked.csv.gz'))
    ch,excluded=swiss(old,partial)
    fi,fu,geo,skips=A['process'](read,records)
    additions=ch+fi
    checks=dict(swiss=stats(ch),swiss_excluded=excluded,finland=stats(fi),finland_rejected=skips,
        coordinates_v2=stats(geo),finland_unlinked=stats(fu))
    if not partial and (R/'AlgaDoc-v3-extend.py').is_file():
        new,extra,counts=runpy.run_path(str(R/'AlgaDoc-v3-extend.py'))['extend'](old,read,records)
        additions+=new;fu+=extra;checks.update(counts)
    allrows=old+additions
    oldids={r['id']for r in old}
    deltaids={r['id']for r in additions}
    assert len(oldids|deltaids)==len(allrows)
    assert len(set(map(natural,additions))-set(map(natural,old)))==len(additions)
    assert len({(r['source'],r['source_record'],r['metric'])for r in additions}-{(r['source'],r['source_record'],r['metric'])for r in old})==len(additions)
    assert not set(r['id']for r in orphan+fu)&(oldids|deltaids)
    assert not set(r['id']for r in geo)-oldids
    for r in additions:
        assert r['metric']!='temperature' and r['spatial_status']=='within'
        assert r['id'] not in oldids and r['hylak_id'].isdigit()
        assert dt.date.fromisoformat(r['date'])<=dt.date(2026,12,27)
        known=dt.datetime.fromisoformat(r['observed_by_utc'])
        if r['available_utc']:known=min(known,dt.datetime.fromisoformat(r['available_utc']))
        assert not I['visible'](r,known-dt.timedelta(microseconds=1))
        assert not I['visible'](r,dt.datetime.fromisoformat(r['date']+'T23:59:59+00:00'))
    print('stats',stats(additions),checks,flush=True)
    if partial:return
    stage=C/'AlgaDoc-v3-export';stage.mkdir(exist_ok=True)
    target=R/'AlgaDoc-v3'
    F['write'].__globals__.update(ROOT=stage,snapshots={})
    key=lambda r:(r['country'],r['hylak_id'],r['date'],r['station'],r['metric'],r['id'])
    rows=sorted(allrows,key=key);delta=sorted(additions,key=key)
    matches=F['satellite'](rows)
    checks['lake_day_matches_delta']=collections.Counter(r['metric']+'_'+r['sensor'] for r in matches if r['id']in deltaids)
    for name,items in [('field',rows),('delta',delta),('unlinked',orphan+fu),('event-coordinates',geo)]:
        F['write'](name+'.csv.gz',F['FIELDS'],items)
    F['write']('matches.csv.gz',F['MATCH'],matches)
    for name in ('MIT.txt','import.py','evidence.csv.gz'):
        F['atomic'](name,(v2/('AlgaDoc-'+name)).read_bytes())
    sums={p.name[8:]:sha(p.read_bytes())for p in stage.glob('AlgaDoc-*')if p.name not in ('AlgaDoc-audit.json','AlgaDoc-validation.json')}
    summary=dict(version='v3',linked=stats(rows),unlinked=stats(orphan+fu),delta=stats(delta),v2=base['sha256']['field.csv.gz'],
       inputs=[records[k]for k in sorted(S['used'])],sha256=sums,satellites=F['write'].__globals__['snapshots'],checks=checks)
    F['save']('audit.json',summary)
    imp=S['dryrun'](stage)
    F['save']('validation.json',imp)
    print('tested',stats(rows),imp['accepted'],imp['skipped'],flush=True)
    if publish:
        assert not target.exists()
        stage.rename(target)
if __name__=='__main__':build('--partial'in sys.argv,'--publish'in sys.argv)
