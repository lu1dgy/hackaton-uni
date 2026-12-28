"""Exact match audit. One scene per acquisition, no imputation or substitution of lake means."""
from pathlib import Path
import runpy,json,csv,sys,collections,contextlib,io,datetime as dt,hashlib,gzip,math
from zoneinfo import ZoneInfo
R=Path(__file__).resolve().parent
O=runpy.run_path(str(R/'AlgaDoc-v3-olci.py')); V=O['V'];path=V['path'];C=V['C']
P=runpy.run_path(str(R/'AlgaDoc-pairs.py'));F=P['F'];A=runpy.run_path(str(R/'AlgaDoc-v3-fi.py'))
def check(r,scene,cell,sh,by):
    # Keep V2 screening identical. A documented profiler at its mooring also
    # qualifies as a physical sample, but never a station or site-radius centre.
    assert r['station_kind'] in ('sampling_event','moored_profiler')
    if r['station_kind']=='moored_profiler':
        assert r['station']=='EPFL:LeXPLORE'and r['hylak_id']=='1261' and r['source_url'].endswith('/809')
        assert r['flag']=='all_0'and r['sampling']=='shallowest_valid_0_2m'
    else:assert r['country']=='Finland'and r['flag']=='unflagged'
    out=P['check'](r,scene,cell,sh,by)
    if out['reason']=='station_position_only':
        assert r['station_kind']=='moored_profiler'
        out.update(passes_qa=1,reason='passed')
    elif out['reason'].startswith('station_position_only|'):
        assert r['station_kind']=='moored_profiler'
        out['reason']=out['reason'].split('|',1)[1]
    out['alternate_offset_minutes']=''
    if r['country']=='Finland'and out['overpass_utc']:
        local=dt.datetime.fromisoformat(r['date']+'T'+r['time_local']).replace(tzinfo=ZoneInfo('Europe/Helsinki'))
        offset=(local-dt.datetime.fromisoformat(out['overpass_utc'])).total_seconds()/60
        out['alternate_offset_minutes']=round(offset,4)
        if abs(offset)>180:out.update(passes_qa=0,reason=out['reason']+'|local_time_outside_3h')
    return out
def assemble(quick=False):
    final=R/'AlgaDoc-v3'
    if quick and not final.exists():
        s=runpy.run_path(str(R/'AlgaDoc-v3.py'));old=list(s['I']['samples'](history=True));ch=s['swiss'](old,True)[0];events=s['A']['process'](s['read'],s['records'])[2]
        allpts=old+ch
    else:
        imp=runpy.run_path(str(final/'AlgaDoc-import.py'))
        allpts=list(imp['samples'](history=True));events=list(imp['read']('event-coordinates.csv.gz'))
    moored={r['source_record'].split('/')[0]:r for r in allpts if r['station_kind']=='moored_profiler'}
    byid={r['id']:r for r in events}
    with contextlib.redirect_stdout(io.StringIO()):fj=list(A['choose']())
    jobs=list(O['swiss_candidates']())+fj
    records=O['ledger']();used=set();derived={};data=[];skip=collections.Counter();raw_scenes=set()
    matrices={}
    for score,day,scene,jrows in jobs:
        file=path('v3-raw-'+scene+'.json')
        if not file.exists():continue
        raw_scenes.add(scene)
        derived[file.name]=F['sha'](file.read_bytes())
        cells={r['field_id']:r for r in json.loads(file.read_bytes())}
        ikey=next(k for k in ('v2-item-'+scene+'.json','v3-item-'+scene+'.json')if k in records)
        meta=V['earlier'](ikey)
        assert meta['id']==scene
        chunks={k for k in records if k.startswith('v3-cell-'+P['tag'](scene)+'-')}
        assert chunks and all(records[k]['url']in {v['href'] for v in meta['assets'].values()}for k in chunks)
        by=max(records[k]['fetched_utc'] for k in chunks)
        used|=chunks|{ikey}
        for row in jrows:
            r=moored.get(row['profile']) if 'profile'in row else byid.get(row['id'])
            if r is None:skip['field_excluded_or_pending']+=1;continue
            assert day==r['date'] and r['metric']=='chlorophyll'
            assert r['station']==row['station']and r['hylak_id']==row['hylak_id']
            assert all(float(r[k])==float(row[k])for k in ('lon','lat'))
            cell=cells.get(row['id'])
            if cell:cell=dict(cell,field_id=r['id'])
            k=r['geometry_file']
            if k not in matrices:matrices[k]=A['G']['Shore'](V['earlier'](k)['features'])
            used.add(k)
            entry=check(r,scene,cell,matrices[k],by)
            data.append(entry)
    if not quick:
        assert len(raw_scenes)==len(list(C.glob('AlgaDoc-v3-raw-*.json')))
    selected=P['select'](data)
    for q in selected:
        assert q['center_inside'] and q['center_valid'] and q['usable_3x3']>=5 and q['cv_3x3']<=.2
        assert q['center_distance_m']<=220 and abs(q['offset_minutes'])<=180
        assert q['alternate_offset_minutes']==''or abs(q['alternate_offset_minutes'])<=180
        assert not set(q['wqsf_center'].split('|'))&O['O']['BAD']
    assert len({q['id'] for q in selected})==len({(q['scene'],q['pixel_row'],q['pixel_col'])for q in selected})==len(selected)
    with (R/'AlgaDoc-v2-pairs.csv').open() as fh:oldpairs=list(csv.DictReader(fh))
    assert {r['id']for r in oldpairs}.isdisjoint({q['id']for q in data})
    summary=dict(granules=len(raw_scenes),screened=len(data),selected=len(selected),valid_centres=sum(q['center_valid']for q in data),
        selected_lake_dates=len({(q['hylak_id'],q['date'])for q in selected}),prior_v2=len(oldpairs),countries=collections.Counter(q['country']for q in selected),
        excluded_profiles=skip,reasons=collections.Counter(q['reason'] for q in data if not q['selected']))
    print(summary)
    if quick:return
    for k in sorted(used):assert F['sha'](path(k).read_bytes())==records[k]['sha256']
    F['write'].__globals__['ROOT']=R
    for name,rows in [('v3-pixel-checks',data),('v3-pairs',selected)]:F['write'](name+'.csv',list(data[0]),rows)
    F['save']('v3-pair-audit.json',dict(summary,inputs=[records[k]for k in sorted(used)],derived=derived,outputs={k:F['sha']((R/k).read_bytes())for k in ('AlgaDoc-v3-pixel-checks.csv','AlgaDoc-v3-pairs.csv')}))
if __name__=='__main__':assemble('--partial'in sys.argv)
