"""AlgaDoc v2. Immutable releases next to v1. No production writes."""
import ast,runpy,io,csv,gzip,zipfile,contextlib,json,hashlib,datetime as dt,math,os,sys
from pathlib import Path
from collections import Counter,defaultdict
root=Path(__file__).resolve().parent
A=runpy.run_path(str(root/'AlgaDoc-rings.py'))
F=runpy.run_path(str(root/'AlgaDoc-field.py'))
raw=A['raw']; I=A['I']; G=A['G']; C=A['C']; D=F['D']; sha=F['sha']; stats=F['stats']
audit=json.loads((root/'AlgaDoc-audit.json').read_bytes())
records={r['key']:r for r in map(json.loads,raw('transfer.jsonl').read_text().splitlines())if r.get('sha256')}
used={rec['key'] for rec in audit['inputs']}
for rec in audit['inputs']:assert records[rec['key']]['sha256']==rec['sha256']
def read(k):
    b=raw(k).read_bytes()
    assert sha(b)==records[k]['sha256']
    used.add(k)
    return b
def event(rows):
    names={x['Nimi']:x['KuvausEnglanniksi']for x in json.loads(read('v2-site.json'))['value']if x['Taulu']=='Naytteenotto'}
    assert all('WGS84' in names[k]for k in ('KoordErLong','KoordErLat'))
    ev=A['event_data'](rows,read)
    xy=sorted(set(ev.values()))
    assert 0<len(xy)<=42
    key=G['geometry_key'](xy,'event')[0]
    d=json.loads(read(key));assert d['spatialReference']['wkid']==4326 and not d.get('exceededTransferLimit')
    sh=G['Shore'](d['features']); loc={p:sh.locate(p,15)for p in xy}
    out=[];excluded=Counter()
    for r in rows:
        if r['id'] not in ev:continue
        x,y=ev[r['id']]
        dist=math.hypot((x-float(r['lon']))*111800*math.cos(math.radians(min(y,float(r['lat'])))),(y-float(r['lat']))*111800)
        lake,why=loc[x,y]
        if dist>float(r['radius_m']):excluded['radius']+=1;continue
        if not lake:excluded[why]+=1;continue
        out.append(dict(r,hylak_id=lake,spatial_status='within',geometry_file=key,lon=str(x),lat=str(y),station_kind='sampling_event',
                        radius_m='',observed_by_utc=max(records[k]['fetched_utc']for k in ('v2-fi-ev-00.json',key,r['source_file']))))
    return out,set(ev),excluded
def dryrun(folder):
    """Compile the current importer run() body verbatim after checking its dependencies.
    Supply a scratch DATA path and read-only scratch inputs, never import project modules."""
    source=(D.parent/'field_import.py').read_bytes()
    tree=ast.parse(source)
    allowed={'collections','functools','pathlib','math','io','csv','json','datetime','gzip','hashlib','zipfile','shapely'}
    keep=[]
    for stmt in tree.body:
        if isinstance(stmt,ast.ImportFrom):
            if stmt.level:continue
            assert stmt.module in allowed
        elif isinstance(stmt,ast.Import):
            assert all(m.name in allowed for m in stmt.names)
        elif isinstance(stmt,ast.Assign):
            if stmt.targets[0].id!='METRICS':continue
        elif isinstance(stmt,ast.FunctionDef):assert stmt.name=='run'
        elif isinstance(stmt,ast.If):continue
        else:assert isinstance(stmt,ast.Expr)
        keep.append(stmt)
    tree.body=keep
    scratch=C/'AlgaDoc-stage-test'
    scratch.mkdir(exist_ok=True)
    shared={}
    for name in ('monitoring.zip','monitoring.json','GLCD-archive.json.gz','lakes.json','optical-sites.json.gz'):
        b=(D/('AlgaDoc-'+name)).read_bytes()
        shared[name]=sha(b)
        (scratch/('AlgaDoc-'+name)).write_bytes(b)
    def lookup(name):
        p=scratch/('AlgaDoc-'+name+'.json')
        return json.loads(p.read_bytes() if p.exists() else gzip.decompress(p.with_suffix('.json.gz').read_bytes()))
    ns=dict(RAW=C,SOURCE=folder,DATA=scratch,save=lambda k,v:None,read=lookup,utc=lambda:dt.datetime.now(dt.timezone.utc).date())
    exec(compile(tree,'AlgaDoc-isolated-import','exec'),ns)
    with contextlib.redirect_stdout(io.StringIO()):ns['run']()
    result=json.loads((scratch/'AlgaDoc-station-import.json').read_bytes())
    result['importer_sha256']=sha(source)
    result['shared']=shared
    with zipfile.ZipFile(scratch/'AlgaDoc-field-samples.zip')as z:
        accepted={r['id'] for name in z.namelist() for r in json.loads(z.read(name))}
    with gzip.open(folder/'AlgaDoc-field.csv.gz','rt')as f:
        required={r['id']for r in csv.DictReader(f)}
    assert required<=accepted and len(required)==result['core_samples']
    assert not result['skipped'],result['skipped']
    return result
def build(version):
    assert version in ('events','centres','global')
    directory=root/('AlgaDoc-'+version)
    stage=C/('AlgaDoc-build-'+version)
    stage.mkdir(exist_ok=True)
    glob=F['write'].__globals__
    glob.update(ROOT=stage,snapshots={})
    write,save=F['write'],F['save']
    old=list(I['read']('field.csv.gz'));others=list(I['read']('unlinked.csv.gz'))
    assert len(others)==19221 and len(old)==24341
    inc,ev,excluded=event(others)
    results={'event':stats(inc),'event_exclusions':excluded}
    if version!='events':
        center=runpy.run_path(str(root/'AlgaDoc-centres.py'))
        new,cert,other=center['extend'](old,others,ev,read,records)
        inc+=new
        results.update(other)
        write('evidence.csv.gz',list(cert[0]),cert)
    if version=='global':
        add,unlinked,addsummary=runpy.run_path(str(root/'AlgaDoc-global.py'))['extend'](read,records)
        inc+=add;others+=unlinked;results.update(addsummary)
    total=old+inc
    ids={r['id'] for r in total}
    assert len(ids)==len(total)
    unlinked=[r for r in others if r['id']not in ids]
    assert all(not r['hylak_id'] for r in unlinked)
    assert len({r['id']for r in unlinked})==len(unlinked)
    day=lambda r:(r['hylak_id'],r['date'])
    key=lambda r:(r['country'],*day(r),r['station'],r['metric'],r['id'])
    total.sort(key=key);inc.sort(key=key)
    matches=F['satellite'](total)
    isnew={r['id'] for r in inc}
    results['matched_delta']=Counter(r['sensor']+':'+r['metric']for r in matches if r['id']in isnew)
    results['new_lakes']=len({r['hylak_id']for r in inc}-{r['hylak_id']for r in old})
    results['new_lake_days']=len(set(map(day,inc))-set(map(day,old)))
    for name,rows in [('field',total),('delta',inc),('unlinked',unlinked)]:write(name+'.csv.gz',F['FIELDS'],rows)
    write('matches.csv.gz',F['MATCH'],matches)
    F['atomic']('MIT.txt',(root/'AlgaDoc-MIT.txt').read_bytes())
    F['atomic']('import.py',(root/'AlgaDoc-import.py').read_bytes())
    sums={p.name[8:]:sha(p.read_bytes())for p in stage.glob('AlgaDoc-*') if p.name not in ('AlgaDoc-audit.json','AlgaDoc-validation.json')}
    summary=dict(version=version,linked=stats(total),unlinked=stats(unlinked),delta=stats(inc),v1=audit['sha256']['field.csv.gz'],
        inputs=[records[k]for k in sorted(used)],sha256=sums,satellites=glob['snapshots'],checks=results)
    save('audit.json',summary)
    imported=dryrun(stage)
    test=runpy.run_path(str(stage/'AlgaDoc-import.py'))
    hist=list(test['samples'](history=True))
    assert len(hist)==len(total)
    for r in hist:
        if r['id']not in isnew:continue
        t=dt.datetime.fromisoformat(r['observed_by_utc'])
        first=min(t,dt.datetime.fromisoformat(r['available_utc'])) if r['available_utc']else t
        assert not test['visible'](r,first-dt.timedelta(microseconds=1))
        assert not test['visible'](r,dt.datetime.fromisoformat(r['date']+'T23:59:59+00:00'))
    save('validation.json',imported)
    print(json.dumps([stats(total),stats(inc),results,imported['accepted'],imported['skipped']],ensure_ascii=False))
    if '--publish'in sys.argv:
        assert not directory.exists()
        stage.rename(directory)
if __name__=='__main__':build(sys.argv[1])
