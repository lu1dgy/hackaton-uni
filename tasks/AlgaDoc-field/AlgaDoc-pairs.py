"""Pixel-only matches. A station-day is not a lake-day mean, even on the same date."""
from pathlib import Path
import csv,gzip,datetime as dt,json,os,math,runpy,sys,hashlib,statistics
import numpy as np
from collections import Counter,defaultdict
R=Path(__file__).resolve().parent
A=runpy.run_path(str(R/'AlgaDoc-rings.py'));C=A['C'];raw=A['raw']
F=runpy.run_path(str(R/'AlgaDoc-field.py'));sha=F['sha']
S=runpy.run_path(str(R/'AlgaDoc-scenes.py'))
I=runpy.run_path(str(R/'AlgaDoc-centres/AlgaDoc-import.py'))
def tag(scene):return scene.split('_')[0]+'-'+scene.split('_')[4]
def select(rows):
    # No use of chlorophyll values or residuals to select a scene; no duplicated field sample/pixel.
    done=set();pixels=set()
    for q in sorted((q for q in rows if q['passes_qa']),key=lambda q:(abs(q['offset_minutes']),-q['usable_3x3'],q['center_distance_m'],q['scene'],q['id'])):
        px=q['scene'],q['pixel_row'],q['pixel_col']
        if q['id'] in done or px in pixels:
            q['reason']='repeat_overpass_or_cell'
            continue
        done.add(q['id']);pixels.add(px)
        q['selected']=1
    return [q for q in rows if q['selected']]
def check(r,scene,cell,sh,by):
    assert r['unit'] in ('µg/L','mg/m³') and r['metric']=='chlorophyll'
    v=float(r['value']);assert math.isfinite(v) and v>0
    result=dict(id=r['id'],station=r['station'],country=r['country'],hylak_id=r['hylak_id'],date=r['date'],time_local=r['time_local'],
       source=r['source'],source_record=r['source_record'],station_kind=r['station_kind'],lon=r['lon'],lat=r['lat'],
       depth_top_m=r['depth_top_m'],depth_bottom_m=r['depth_bottom_m'],method=r['method'],field_flag=r['flag'],field_ug_L=v,scene=scene,
       sensor='OLCI_WFR_CHL_NN',product_scope='point_cell',original_archive=0,pixel_row='',pixel_col='',center_distance_m='',
       cell_lon='',cell_lat='',overpass_utc='',offset_minutes='',pixel_mg_m3='',wqsf_center='',center_valid=0,
       center_inside=0,usable_3x3=0,cv_3x3='',passes_qa=0,selected=0,reason='no_localization_in_granule',
       pair_observed_by_utc=max(r['observed_by_utc'],by))
    if not cell:return result
    assert r['hylak_id']==cell['hylak_id'] and scene==cell['scene'] and cell['station']==r['station'] and r['id']==cell['field_id']
    t=dt.datetime.fromisoformat(cell['utc'])
    begin,end=[dt.datetime.strptime(s,'%Y%m%dT%H%M%S').replace(tzinfo=dt.timezone.utc)for s in scene.split('_')[4:6]]
    within_scene=begin-dt.timedelta(seconds=2)<=t<=end+dt.timedelta(seconds=2)
    timed=bool(r['time_local'])
    offset=None
    if timed:
        obs=dt.datetime.fromisoformat(r['date']+'T'+r['time_local'])
        assert obs.tzinfo and t.astimezone(obs.tzinfo).date()==obs.date()
        offset=(obs-t).total_seconds()/60
    val=np.asarray(cell['mg_m3']);valid=np.asarray(cell['valid'])
    xy=np.stack([cell['lon'],cell['lat']],axis=-1)
    assert val.shape==xy.shape[:2]==valid.shape
    ctr=xy[1,1]
    x,y=float(r['lon']),float(r['lat'])
    d=np.hypot((xy[:,:,0]-x)*math.cos(math.radians(y)),xy[:,:,1]-y)*111200
    assert abs(d[1,1]-cell['distance_m'])<.01 and abs(d.min()-d[1,1])<.001
    inside=np.array([[sh.locate((float(x),float(y)),15)[0]==r['hylak_id'] for x,y in row] for row in xy])
    good=valid&inside&np.isfinite(val)&(val>0)
    if valid[1,1]:assert val[1,1]>0
    cv=float(np.std(val[good],ddof=1)/np.mean(val[good])) if good.sum()>=2 else math.inf
    result.update(pixel_row=cell['center_row'],pixel_col=cell['center_col'],center_distance_m=cell['distance_m'],
             cell_lon=ctr[0],cell_lat=ctr[1],overpass_utc=cell['utc'],offset_minutes=round(offset,4) if timed else '',
             pixel_mg_m3=round(float(val[1,1]),8) if valid[1,1] else '',wqsf_center='|'.join(cell['flags_center']),
             center_valid=int(valid[1,1]),center_inside=int(inside[1,1]),usable_3x3=int(good.sum()),cv_3x3=round(cv,5) if math.isfinite(cv)else '')
    why=[]
    if not within_scene:why.append("granule_overlap")
    if r['station_kind']not in ('sampling_point','sampling_event'):why.append('station_position_only')
    if not timed:why.append('time_unknown')
    elif abs(offset)>180:why.append('outside_3h')
    if not r['depth_top_m']or float(r['depth_bottom_m']or r['depth_top_m'])>2:why.append('depth')
    if not valid[1,1]:why.append('wqsf_or_fill')
    if not inside[1,1]:why.append('center_outside_or_shore')
    if d[1,1]>220:why.append('distance_gt_220m')
    if val.shape!=(3,3):why.append('edge')
    if good.sum()<5:why.append('fewer_than_5')
    elif cv>.2:why.append('cv_above_20pct')
    result.update(reason='|'.join(why) or 'passed',passes_qa=int(not why))
    return result
def write(out,manifest,partial=False):
    chosen=select(out)
    assert len(set(q['id'] for q in chosen))==len(chosen)
    assert len({(q['scene'],q['pixel_row'],q['pixel_col'])for q in chosen})==len(chosen)
    assert all(q['center_valid'] and q['center_inside']and q['usable_3x3']>=5 and abs(q['offset_minutes'])<=180 and q['cv_3x3']<=.2 for q in chosen)
    assert not any(q['station_kind']=='station_center_only'for q in chosen)
    label='v2-review' if partial else 'v2'
    folder=C if partial else R
    F['write'].__globals__['ROOT']=folder
    for name,values in [('pixel-checks',out),('pairs',chosen)]:
        F['write'](label+'-'+name+'.csv',list(out[0]),values)
    manifest.update(n=len(out),unique_fields=len({r['id']for r in out}),selected=len(chosen),
         localized=sum(r['pixel_row']!='' for r in out),center_valid=sum(q['center_valid'] for q in out),
         passed=sum(q['passes_qa'] for q in out),lake_days=len({(r['hylak_id'],r['date']) for r in chosen}),
         day_counts=Counter(r['hylak_id']+'@'+r['date']for r in chosen),exclusion=Counter(q['reason'] for q in out if not q['selected']))
    print({k:v for k,v in manifest.items()if k not in ('inputs','derived','exclusion','sha256')})
    manifest['sha256']={n:sha((folder/('AlgaDoc-'+label+'-'+n+'.csv')).read_bytes()) for n in ('pixel-checks','pairs')}
    F['save'](label+'-pair-audit.json',manifest)
def process(partial):
    data=[];meta={'inputs':[],'derived':{}}
    records={a['key']:a for a in map(json.loads,raw('transfer.jsonl').read_text().splitlines())if a.get('sha256')}
    use=set()
    sites=S['groups']()
    for date,rows in sorted(sites.items()):
        key='v2-stac-'+date+'-'+rows[0]['country']+'.json'
        use.add(key)
        stac=json.loads(raw(key).read_bytes())
        for m in stac['features']:
            scene=m['id'];p=raw('v2-cells-'+scene+'.json')
            if not p.exists() and partial:continue
            a=json.loads(p.read_bytes())
            meta['derived'][p.name]=sha(p.read_bytes())
            chunks={k for k in records if k.startswith('v2-olci-'+tag(scene)+'-')}
            assert chunks
            assert all(records[k]['url']in {v['href']for v in m['assets'].values()}for k in chunks)
            by=max(records[k]['fetched_utc']for k in chunks)
            use.update(chunks)
            cells={v['field_id']:v for v in a}
            assert len(cells)==len(a)
            geo={}
            for r in rows:
                k=r['geometry_file'];use.add(k)
                if k not in geo:geo[k]=A['G']['Shore'](json.loads(raw(k).read_bytes())['features'])
                data.append(check(r,scene,cells.get(r['id']),geo[k],by))
    for k in sorted(use):
        assert sha(raw(k).read_bytes())==records[k]['sha256']
        meta['inputs'].append(records[k])
    write(data,meta,partial)
if __name__=='__main__':process('--partial'in sys.argv)
