"""Check the installed AlgaDoc importer, forecast reader, timeline and offline batch without touching shared outputs."""
import ast,collections,contextlib,csv,gzip,inspect,json,sys
from pathlib import Path
from unittest.mock import patch
from modules.outlook import batch,forecast,field,optical_series as reader,timeline,spatial,field_import

def source_dir():
    # Resolve only the loaded function. The on-disk source can change while a process waits.
    values=[p for p in reader.import_series.__code__.co_consts
           if isinstance(p,str) and p.endswith('AlgaDoc-optical-history.json.gz')
           and p.startswith('tasks/AlgaDoc-optical/')]
    if len(values)==1:
        rel=Path(values[0]).parent
        assert not rel.is_absolute() and '..' not in rel.parts
        return rel
    raise ValueError('Unexpected importer path. Inspect the loaded import_series function.')

@contextlib.contextmanager
def sandbox(shadow):
    root=batch.DATA
    shadow.mkdir(parents=True,exist_ok=True)
    real_open,real_exists,real_glob=Path.open,Path.exists,Path.glob
    def dispatch(p,mode='r',*a,**kw):
        if p.parent==root and (any(k in mode for k in 'wax+') or real_exists(shadow/p.name)):
            p=shadow/p.name
        return real_open(p,mode,*a,**kw)
    def exists(p,*a,**kw):
        return (p.parent==root and real_exists(shadow/p.name)) or real_exists(p,*a,**kw)
    def glob(p,pattern,*a,**kw):
        yield from real_glob(p,pattern,*a,**kw)
        if p==root:
            for path in real_glob(shadow,pattern,*a,**kw):
                if not real_exists(root/path.name):yield root/path.name
    forecast.read.cache_clear()
    try:
        with patch.object(Path,'open',dispatch),patch.object(Path,'exists',exists),patch.object(Path,'glob',glob), \
             patch.object(reader,'DATA',shadow),patch.object(field,'DATA',shadow),patch.object(batch,'ASSETS',shadow):
            yield
    finally:
        forecast.read.cache_clear()

def fingerprint():
    return {Path(m.__file__).name:reader.digest(Path(m.__file__).read_bytes())
            for m in (reader,batch,forecast,timeline,spatial,field_import)}

def run(root,history,links,all_sites=True):
    codes=fingerprint()
    dest=root/source_dir()
    checks=json.loads((dest/'AlgaDoc-checksums.json').read_bytes())
    shadow=root/'modules/outlook/data'
    data=batch.DATA
    shadow.mkdir(parents=True,exist_ok=True)
    for f in data.glob('AlgaDoc-spatial-*.json'):
        (shadow/f.name).write_bytes(f.read_bytes())
    expected={str(l['hydrolakes']):l for l in history['lakes'] if l['days']}
    with sandbox(shadow):
        reader.import_series()
        forecast.read.cache_clear()
        loaded=forecast.read('optical-history')
        assert loaded==expected, 'imported rows differ'
        audit=forecast.read('optical-audit')
        assert audit['sha256']==checks['AlgaDoc-optical-history.json.gz']
        assert audit['days']==history['stats']['lake_days'] and audit['metrics']==history['stats']['metrics']
        stats=audit['station_matches']
        assert stats['sha256']==checks['AlgaDoc-optical-stations.csv.gz'] and stats['rows']==len(links)
        assert stats['training_used']==0
        for k,field_name,value in [('same_local_day','delta_local_days',0),('strict_pre_sample','strict_pre_sample',1),
                                   ('all_scenes_within_24h','all_scenes_within_24h',1),('valid_center','center_status','valid_center')]:
            assert stats.get(k,0)==sum(x[field_name]==value for x in links),(k,stats.get(k))
        results=dict(sha256=codes,importer_input=str(source_dir()),importer=audit)
        if not all_sites:return results
        seen=set()
        calls=collections.Counter()
        examples=set()
        mismatches=[]
        levels=forecast.read('levels')['lakes']
        contrasts=forecast.read('contrasts')
        combined={'levels':set(),'depths':set()}
        all_context={'levels':set(),'depths':set()}
        original=batch.evaluate
        def evaluate(i,date,*args,**kwargs):
            item=original(i,date,*args,**kwargs)
            key=str(i)
            if key in levels:
                assert item['level_tracks']['series']==levels[key]['series']
                all_context['levels'].add(key)
                if key in expected:combined['levels'].add(key)
            if key in contrasts:
                assert item['paired_depths']==contrasts[key]
                all_context['depths'].add(key)
                if key in expected:combined['depths'].add(key)
            if key not in expected:return item
            lake=expected[key]
            assert item['optical_history']==lake and item['issued']==str(date) and not item['replay']
            last=lake['days'][-1]
            assert last['date']<=str(date)
            assert all(r['date']<=str(date) for r in lake['days'])
            if args:examples.add(key)
            else:seen.add(key)
            calls[key]+=1
            sp=item.get('spatial',{})
            latest=sp.get('optical',[{}])[0] if sp.get('optical') else {}
            reported=[sp.get('change_per_day'),sp.get('season',{}).get('delta_median'),latest.get('sd'),sp.get('recent',{}).get('fraction')]
            diff=[k for k,v in zip(reader.KEYS,reported) if ((v is None)!=(last[k] is None) or
                       (v is not None and last[k] is not None and abs(v-last[k])>1e-4))]
            if last['date']!=latest.get('date') or diff:
                mismatches.append(dict(hydrolakes=i,call='example' if args else 'index',history=last['date'],
                                       map=latest.get('date'),metrics=diff))
            return item
        with patch.object(batch,'evaluate',evaluate):
            batch.publish(live=False)
        csv_rows=timeline.rows(data)
        payload=json.loads((shadow/'AlgaDoc-outlook.json').read_bytes())
        assert seen==set(expected),('missing from batch',sorted(set(expected)-seen))
        assert set(csv_rows)==set(payload['catalogue']) and seen.issubset(csv_rows)
        assert all(csv_rows[k]['issue_UTC']==payload['issued'] for k in seen)
        assert not any(row['call']=='index' for row in mismatches),mismatches
        with (shadow/'AlgaDoc-periods.csv').open(encoding='utf-8-sig') as f:
            days={r['HydroLAKES']:r for r in csv.DictReader(f) if r['HydroLAKES'] in seen}
        assert days.keys()==seen and all('Sentinel-2' in row['sources'].split('|') for row in days.values())
        for k in seen:
            actual=[d['date'] for d in expected[k]['days'] if d['date']>='2023-01-01']
            assert int(days[k]['since_2023_days'])>=len(actual)
            assert not actual or (days[k]['first']<=min(actual) and days[k]['last']>=max(actual))
        growth=json.loads((shadow/'AlgaDoc-growth.json').read_bytes())
        total=growth['sources']['Sentinel-2']['current']
        results['context']=dict(checked={k:len(v)for k,v in all_context.items()},
            optical_overlap={k:sorted(map(int,v))for k,v in combined.items()})
        results['batch']=dict(issued=payload['issued'],catalogue=len(csv_rows),index_verified=len(seen),
            history_lake_days=sum(len(v['days'])for v in expected.values()),example_calls=len(examples),
            example_map_differences=mismatches,all_timeline_sentinel2=total,
            optical_sites_only=sorted(int(k) for k in seen if csv_rows[k]['history_source']=='Sentinel-2'),
            timeline_verified=len(days),index_sha256=reader.digest((shadow/'AlgaDoc-outlook.csv').read_bytes()))
    assert codes==fingerprint(),'outlook code changed during run'
    return results
