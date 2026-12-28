"""Count unique, dated water observations in the series actually published by AlgaDoc."""
from collections import defaultdict,Counter
from pathlib import Path
from .archive import day,iso,DATA,CACHE
from .spatial import utc
import csv,json,gzip,zipfile,hashlib,sys
BASE=DATA.parent/'reference'/'AlgaDoc-5914.json.gz'
START='2023-01-01'
def load(root,name):
    p=root/('AlgaDoc-'+name+'.json')
    if p.exists():return json.loads(p.read_bytes())
    return json.loads(gzip.decompress(p.with_suffix('.json.gz').read_bytes()))

def dates(root):
    result=defaultdict(lambda:defaultdict(set))
    def add(src,i,d):
        if d>=START:
            assert len(d)==10 and i.isdigit() and iso(day(d))==d and d<=str(utc())
            result[src][i].add(d)
    for source in ('measurements','stations','GEMS-recent','surveys','field-samples'):
        p=root/('AlgaDoc-'+source+'.zip')
        if source=='field-samples' and not p.exists():continue
        with zipfile.ZipFile(p)as z:
            for key in z.namelist():
                if key=='locations':continue
                rows=json.loads(z.read(key))
                if source in ('measurements','stations'):
                    product,i=key.split('/')
                    for r in rows:add(product if source=='measurements' else 'WQP',i,r[0])
                elif source=='field-samples':
                    for r in rows:
                        label='Station centre ' if r.get('station_kind')=='station_center_only' else 'Station '
                        add(label+r['country'],key,r['date'])
                else:
                    for r in rows:add(source,key,r[0])
    if (root/'AlgaDoc-water-context.zip').exists():
        with zipfile.ZipFile(root/'AlgaDoc-water-context.zip')as z:
            for i in z.namelist():
                bundle=json.loads(z.read(i))
                fields=bundle['columns']
                for row in bundle['observations']:
                    kind='Station centre ' if row[fields.index('coordinate_role')]=='station_center_only' else 'Station '
                    add(kind+'chemistry',i,row[fields.index('date')])
    if (root/'AlgaDoc-alpine.zip').exists():
        with zipfile.ZipFile(root/'AlgaDoc-alpine.zip')as z:
            for name in z.namelist():
                product,i=name.split('/')
                for r in json.loads(z.read(name)):add('Alplakes '+product,i,r[0])
    if (root/'AlgaDoc-optical-history.json.gz').exists():
        for i,a in load(root,'optical-history').items():
            for r in a['days']:add('Sentinel-2',i,r['date'])
    if (root/'AlgaDoc-levels.json.gz').exists():
        for i,level in load(root,'levels')['lakes'].items():
            for track in level['series']:
                for r in track['rows']:add('NASA USDA GWM',i,r[0])
    for p in root.glob('AlgaDoc-spatial-*.json'):
        i=p.stem.split('-')[-1]
        a=json.loads(p.read_bytes())
        for k,src in [('thermal','Landsat'),('optical','Sentinel-2'),('seasonal','Sentinel-2')]:
            for r in a.get(k,[]):add(src,i,r['date'])
    return result

def fitcounts(root):
    report={}
    for family,p in [('GLCD','GLCD-validation'),('Weather','water-weather')]:
        for name,v in load(root,p).items():
            if 'train_lakes' in v:report[family+'_'+name]=[v['train_lakes'],v.get('training',v.get('train'))]
    return report
def rows(root):
    with (root/'AlgaDoc-outlook.csv').open(encoding='utf-8-sig')as f:
        return {r['hydrolakes']:r for r in csv.DictReader(f)}
def risk(records,h):
    return {i for i,r in records.items() if r['p'+str(h)]}
def snapshot(root):
    records=rows(root)
    assert len(records)==5914 and set(r['issue_UTC'] for r in records.values())=={'2026-12-27'}
    data=dict(ids=sorted(records,key=int),counts=load(root,'support'),fit=fitcounts(root),
              risk={str(h):sorted(risk(records,h),key=int)for h in (14,30)},days=dates(root),
              inputs={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(root.glob('AlgaDoc-*'))})
    BASE.parent.mkdir(exist_ok=True)
    b=json.dumps(data,sort_keys=True,separators=(',',':'),default=sorted).encode()
    if BASE.exists():assert b==gzip.decompress(BASE.read_bytes())
    else:BASE.write_bytes(gzip.compress(b,mtime=0))
def pairs(s,ids):
    return {(i,t)for i,a in s.items() if i in ids for t in a}
def summary(a):
    days={d for i,d in a}
    return dict(lakes=len({i for i,t in a}),lake_days=len(a),calendar_dates=len(days),
                first=min(days,default=None),last=max(days,default=None))
def compare(a,b):
    return dict(current=summary(b),previous=summary(a),added=summary(b-a),removed=summary(a-b),
                newly_observed_lakes=len({i for i,t in b}-{i for i,t in a}))
def update(counts,issued,property_ids):
    base=json.loads(gzip.decompress(BASE.read_bytes()))
    before=set(base['ids'])
    records=rows(DATA)
    ids=set(records)
    old=base['days']
    now=dates(DATA)
    a=set();b=set();by_source={}
    direct=set();quality=set()
    for source in sorted(set(old)|set(now)):
        ref=pairs(old.get(source,{}),before)
        cur=pairs(now.get(source,{}),ids)
        by_source[source]=compare(ref,cur)
        a.update(ref);b.update(cur)
        if not source.startswith('Station centre '):direct.update(cur)
        if source!='NASA USDA GWM':quality.update(cur)
    months=[f'{2023+j//12}-{1+j%12:02d}' for j in range((int(issued[:4])-2023)*12+int(issued[5:7]))]
    data=defaultdict(set)
    for i,t in b:data[i].add(t)
    recent={i for i,v in data.items() if 0<=day(issued)-day(max(v))<=30}
    counts['quality_le30']=len({i for i,t in quality if 0<=day(issued)-day(t)<=30})
    counts['quality_since_2023']=len({i for i,t in quality})
    counts['station_centre_only']=len(set(data)-{i for i,t in direct})
    counts['water_le30']=len(recent)
    counts['observed_since_2023']=len(data)
    aqua=load(DATA,'aqua-next')
    usage={h:{(i,r['input_date']) for i,s in aqua.items() if i in ids for r in s
              if r['lead']==h and r['issued']==issued}for h in (14,30)}
    active={h:{i for i,d in obs} for h,obs in usage.items()}
    for h in active:assert len(active[h])==counts.get('aqua_temperature_'+str(h),0)
    with (DATA/'AlgaDoc-periods.csv').open('w',encoding='utf-8-sig',newline='')as f:
        w=csv.writer(f)
        w.writerow(['HydroLAKES','country','since_2023_days','first','last','sampled_months','missing_months','sources','new_lake_days','temperature_14','temperature_30','recent_water_input_14','recent_water_input_30','aqua14','aqua30',*months])
        for i in sorted(ids,key=int):
            r=records[i];days=data.get(i,set())
            m=Counter(d[:7]for d in days)
            assert set(m)<=set(months)
            w.writerow([i,r['country'],len(days),min(days,default=''),max(days,default=''),len(m),len(months)-len(m),
                        '|'.join(s for s in sorted(now)if i in now[s]),sum((i,t)not in a for t in days),
                        *[int(i in property_ids[h])for h in (14,30)],
                        *[int(r['mode'+h] in ('recent','aqua','olci','glcd'))for h in ('14','30')],
                        *[int(i in active[h])for h in (14,30)],*[m[t] for t in months]])
    info=dict(reference=base['counts']['issued'],issued=issued,reference_sha256=hashlib.sha256(BASE.read_bytes()).hexdigest(),
          scope='Distinct HydroLAKES ID and date among indexed satellite water series, station archive including chemistry bounds, WQP, GEMS, NASA USDA GWM, surveys and retained spatial observations. Excludes water exchange, weather, toxin test counts, model outputs and point-only optical observations.',
          comparison='Issue dates differ by one or more days. Catalogue and forecast counts are descriptive, not a skill comparison.',
          catalogue=dict(previous=len(before),current=len(ids),added=len(ids-before),removed=len(before-ids)),
          dates=compare(a,b),sources=by_source,annual={year:summary({(i,d) for i,d in b if d.startswith(str(year))})for year in range(2023,int(issued[:4])+1)},
          excluding_levels=summary(quality),excluding_station_centres=summary(direct),new_ids_with_water=len(set(data)-before),last30_with_forecast=len(recent & (risk(records,14)|risk(records,30))),
          forecasts={},fits={})
    for h in ('14','30'):
        x=set(base['risk'][h]);y=risk(records,h)
        info['forecasts'][h]=dict(previous=len(x),current=len(y),added=len(y-x),removed=len(x-y),new_catalogue_ids=len(y-before),
            recent_weather=sum(records[i]['mode'+h] in ('power','atmosphere') for i in y),
            recent_water=sum(records[i]['mode'+h] in ('aqua','olci','glcd','recent') for i in y),
            temperature_new_ids=len(property_ids[int(h)]-before))
    for h,trial in load(DATA,'aqua-trial').items():
        pairs_used=usage[int(h)]
        info['forecasts'][h]['aqua_temperature']=dict(**summary(pairs_used),new_ids=len(active[int(h)]-before),
            new_input_dates=summary(pairs_used-pairs(old.get('aqua',{}),before)))
        info['fits']['Aqua_'+h]={k:trial.get(k) for k in ('train','train_lakes','train_input_lake_days','train_dates',
            'train_first','train_last','new_input_lake_days','new_input_lakes','new_catalogue_ids','enabled')}
        if 'refit' in trial:
            info['fits']['Aqua_candidate_'+h]={k:trial['refit'].get(k) for k in info['fits']['Aqua_'+h]}
            info['fits']['Aqua_candidate_'+h]['deployed']=trial['comparison']['replaced']
    for name,(n,r) in fitcounts(DATA).items():
        m,t=base['fit'].get(name,[0,0])
        info['fits'][name]=dict(lakes=n,rows=r,net_lakes=n-m,net_rows=r-t)
    (DATA/'AlgaDoc-growth.json').write_text(json.dumps(info,indent=1,ensure_ascii=False))
    print('Coverage',info['catalogue'],info['dates'],info['forecasts'])
    return {k:info[k]for k in ('reference','dates','catalogue','new_ids_with_water','last30_with_forecast')}

if __name__=='__main__' and sys.argv[1:]==['--freeze']:snapshot(CACHE/'reference7')
