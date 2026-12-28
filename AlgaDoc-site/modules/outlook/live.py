"""Bounded refresh of fixed interior points. Local disk plus optional Vercel regional cache."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import time,json,datetime as dt,threading,os,tempfile,gzip,zipfile,math
from .archive import DATA,CACHE,iso,day
from .spatial import utc,LAND
from .forecast import read
from .alpine_live import scan,additions
import requests
LIMIT=threading.BoundedSemaphore(2)
LOCKS=[threading.Lock() for _ in range(31)]
CACHE_DAYS=45

@lru_cache(1)
def runtime():
    if os.getenv('VERCEL'):
        try:
            from vercel.cache import RuntimeCache
            return RuntimeCache(namespace='AlgaDoc-observations-v1',strict=True)
        except (ImportError,OSError):pass

def cached(i,root):
    key=f'{i}-water.json'
    path=root/key
    saved={}
    try:
        if path.exists():saved=json.loads(path.read_text())
    except (OSError,ValueError):pass
    if runtime() and time.time()-saved.get('checked_at',0)>1800:
        try:
            remote=runtime().get(key)
            if isinstance(remote,dict) and remote.get('checked_at',0)>saved.get('checked_at',0):saved=remote
        except Exception:pass
    return saved

def persist(i,root,data):
    key=f'{i}-water.json'
    root.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile(mode='w',dir=root,delete=False) as f:
        json.dump(data,f,separators=(',',':'),allow_nan=False)
    Path(f.name).replace(root/key)
    if runtime():
        try:
            runtime().set(key,data,{'ttl':86400*CACHE_DAYS})
        except Exception:pass

def merge(obs,update):
    """Only keep one row on a date, choosing the higher coverage observation."""
    out=dict(obs)
    for sensor,rows in update.get('observations',{}).items():
        section=dict(out.get(sensor,{}))
        existing={r[0]:r for r in section.get('tail',[])}
        if section.get('latest'):existing[section['latest'][0]]=section['latest']
        added=0
        for row in rows:
            if row[0] not in existing:added+=1
            if row[0] not in existing or row[1]>existing[row[0]][1]:existing[row[0]]=row
        if not existing:continue
        values=sorted(existing.values())
        missing=set(section.get('missing_months',[]))
        if not section:
            missing={f'{2023+j//12}-{j%12+1:02}'for j in range((utc().year-2023)*12+utc().month)}
        missing.difference_update(r[0][:7]for r in values)
        section.update(latest=values[-1],end=values[-1][0],start=section.get('start',values[0][0]),
                       tail=[r for r in values if day(r[0])>=day(str(utc()))-40],n=section.get('n',0)+added,
                       months=section.get('months',0)+len(set(r[0][:7]for r in values if r[0]>section.get('end','') and r[0][:7]!=section.get('end','')[:7])),
                       missing_months=sorted(missing))
        out[sensor]=section
    if update:out['refresh']={k:v for k,v in update.items() if k not in ('observations','power','alpine')}
    return out

def optical(i,pts,newer,stop):
    from .olci import catalogue,inspect_scene
    if len(pts[-1])<3:return [],'insufficient_interior'
    now=utc()
    since=max(str(now-dt.timedelta(days=14)),newer)
    if since>=str(now):return [],'up_to_date'
    xy=pts[-1][len(pts[-1])//2]
    found=catalogue(*xy,since,str(now),6)
    valid=[r for r in found if r['properties']['datetime'][:10]>newer and r['bbox'][2]-r['bbox'][0]<85]
    if not valid:return [],'no_new_scene' if found else 'no_scene'
    for item in sorted(valid,key=lambda r:r['properties']['datetime'],reverse=True)[:2]:
        if time.monotonic()>stop:return [],'time_limit'
        a=inspect_scene(item,{i:pts},deadline=stop)
        if i in a['values']:
            return [[a['date'],*a['values'][i],a['scene']]],'updated'
    return [],'no_usable_pixels'

def temperature(i,pts,newer,stop):
    from .thermal import tiles,process
    groups=tiles({i:pts})
    total=sum(len(v[i]) for v in groups.values())
    if total<3:return [],'insufficient_interior'
    if len(groups)>3:return [],'use_bulk_composites'
    daily={}
    for (h,v),mapping in groups.items():
        r,c=next(iter(mapping[i]))
        lat=90-(1200*v+r+.5)/120
        lon=((1200*h+c+.5)/120-180)/math.cos(math.radians(lat))
        q=dict(collections='modis-11A2-061',bbox=f'{lon-.0001},{lat-.0001},{lon+.0001},{lat+.0001}',
            datetime=str(utc()-dt.timedelta(days=34))+'T00:00:00Z/'+str(utc())+'T23:59:59Z',limit=20,
            fields='id,properties.datetime,assets.LST_Day_1km.href,assets.QC_Day.href')
        res=requests.get(LAND,params=q,timeout=(6,16))
        res.raise_for_status()
        for item in res.json()['features']:
            src=item['id']
            if not src.startswith('MYD11A2.') or f'.h{h:02}v{v:02}.' not in src:continue
            d=dt.datetime.strptime(src.split('.')[1][1:],'%Y%j').date()
            end=str(min(d+dt.timedelta(days=7),dt.date(d.year,12,31)))
            if end<=newer:continue
            urls=[item['assets'][k]['href']for k in ('LST_Day_1km','QC_Day')]
            if all(x.startswith('https://modiseuwest.blob.core.windows.net/modis-061-cogs/MYD11A2/') for x in urls):
                daily.setdefault(end,{})[(h,v)]=([src,*urls],mapping)
    if not daily:return [],'no_new_composite'
    for end,scenes in sorted(daily.items(),reverse=True)[:2]:
        sums=square=n=0
        codes=[]
        for obs,mapping in scenes.values():
            if time.monotonic()>stop:return [],'time_limit'
            row=process(end,obs,mapping)
            codes.append(obs[0])
            s,q,k,_=row['cells'].get(i,[0,0,0,0])
            sums+=s;square+=q;n+=k
        if n>=3 and .25*total<=n<=total:
            return [[end,n,total,round(sums/n,4),round(math.sqrt(max(0,square/n-(sums/n)**2)),4),codes]],'updated'
    return [],'no_usable_pixels'

def refresh(i,root,fetch=False,seconds=48):
    key=str(i)
    if not any(key in read(table)for table in ('lakes','more-lakes','field-index','optical-sites','alpine-index')):return {}
    # Snapshot writes are atomic. Reading a series must never wait behind a
    # network refresh of the same lake (or another lake sharing its lock).
    if not fetch:return cached(i,root)
    with LOCKS[i%len(LOCKS)]:
        state=cached(i,root)
        stamp=state.get('checked_at',0)
        checked=dt.datetime.fromtimestamp(stamp,dt.timezone.utc).date()
        same_day=checked==utc() and state.get('issue_utc',str(checked))==str(utc())
        if same_day and 0<=time.time()-stamp<state.get('retry',21600):return state
        pts=read('interior').get(key) or read('station-interior').get(key)
        issued=str(utc())
        base=merge(read('observation-index').get(key,{}),state)
        if not LIMIT.acquire(blocking=False):return dict(state,busy=True)
        def check(pair):
            name,fn=pair
            try:return fn(key,pts,base.get(name,{}).get('end',''),stop)
            except (requests.Timeout,TimeoutError):return [],'time_limit'
            except (ImportError,OSError,ValueError,KeyError,RuntimeError,requests.RequestException):return [],'source_unavailable'
        try:
            stop=time.monotonic()+seconds
            jobs={'olci':optical,'aqua':temperature} if pts else {}
            power=state.get('power') or {}
            if power.get('issued')!=issued:power={}
            forecastable=read('lakes').get(key,[0]*6)[5]>=60 or key in read('GLCD-archive')
            weather_status='up_to_date'
            site=read('alpine-index').get(key)
            with ThreadPoolExecutor(4) as pool:
                alpine=pool.submit(scan,site,state.get('alpine'),stop,issued) if site else None
                api=None
                needs_aqua=any(key in model.get('eligible_history',{}) and model.get('enabled') for model in read('aqua-trial').values())
                if (forecastable or needs_aqua) and not power and (needs_aqua or issued not in read('power-anomalies').get(key,{})):
                    from .power import online
                    api=pool.submit(online,key,issued)
                result=dict(zip(jobs,pool.map(check,jobs.items())))
                if api:
                    try:
                        power=api.result() or {}
                        weather_status='updated' if power else 'weather_incomplete'
                    except (requests.RequestException,LookupError,ValueError,TypeError,OSError):
                        weather_status='source_unavailable'
            statuses={k:v[1] for k,v in result.items()}
            updated_alpine={}
            if alpine:
                updated_alpine,checks=alpine.result()
                statuses.update({'Alplakes '+k:v for k,v in checks.items()})
            if not pts and not alpine:statuses['all']='insufficient_interior'
            if forecastable or needs_aqua:statuses['power']=weather_status
            values={}
            for source,(rows,status) in result.items():
                previous=state.get('observations',{}).get(source,[])
                values[source]=[r for r in previous+rows if r[0]>=str(utc()-dt.timedelta(days=CACHE_DAYS))]
            retry=1800 if set(statuses.values())&{'source_unavailable','time_limit','weather_incomplete'} else 21600
            now=int(time.time())
            new=dict(issue_utc=issued,checked_at=now,checked_utc=dt.datetime.fromtimestamp(now,dt.timezone.utc).isoformat(timespec='seconds'),
                     observations=values,alpine=updated_alpine,status=statuses,retry=retry,power=power)
            persist(i,root,new)
            return new
        finally:LIMIT.release()

def series(i,update):
    values={}
    for name,labels in [('measurements',('aqua','olci','glcd')),('stations',('temperature','chlorophyll','turbidity','secchi'))]:
        with zipfile.ZipFile(DATA/f'AlgaDoc-{name}.zip') as z:
            for k in labels:
                key=f'{k}/{i}'
                if key in z.NameToInfo:
                    rows=json.loads(z.read(key))
                    if name=='stations':
                        # Dated daily medians are kept separate by station, method, depth and units.
                        from statistics import median
                        by={}
                        for d,site,v,u,depth,du,method,*rest in rows:
                            by.setdefault((d,site,u,depth,du,method),[]).append(v)
                        rows=[[d,site,median(vals),u,dep,du,m,len(vals)] for (d,site,u,dep,du,m),vals in sorted(by.items())]
                    values[k]=rows
    with zipfile.ZipFile(DATA/'AlgaDoc-GEMS-recent.zip') as z:
        if str(i) in z.NameToInfo:
            mapping={'Chl-a':('chlorophyll','mg/l'),'TRANS':('transparency','m'),'TURB':('turbidity','NTU'),'TEMP':('temperature','°C')}
            for d,site,k,depth,v,quality,method,integrated in json.loads(z.read(str(i))):
                label,unit=mapping[k]
                values.setdefault(label,[]).append([d,'GEMS '+site,v,unit,depth,'m',method,1,quality,integrated])
            for k in values:
                if k not in ('olci','aqua','glcd'):values[k].sort(key=lambda r:r[0])
    with zipfile.ZipFile(DATA/'AlgaDoc-surveys.zip') as z:
        if str(i) in z.NameToInfo:
            for row in json.loads(z.read(str(i))):
                values.setdefault(row[-1],[]).append(row[:-1])
            for k in values:
                if k not in ('olci','aqua','glcd'):values[k].sort(key=lambda r:r[0])
    with zipfile.ZipFile(DATA/'AlgaDoc-field-samples.zip') as z:
        if str(i) in z.NameToInfo:
            for r in json.loads(z.read(str(i))):
                depth=r['depth_top_m']
                if r['depth_bottom_m']:depth=(depth or '?')+'–'+r['depth_bottom_m']
                method=' · '.join(q for q in [r['sampling'],r['method']]if q and q!='unknown')
                if r.get('station_kind')=='station_center_only':
                    method+=' · Station centre only, sampling location unknown'
                values.setdefault(r['metric'],[]).append([r['date'],r['source']+' '+r['station'],float(r['value']),r['unit'],depth,'m',method,1,None,None,r['id']])
            for k in values:
                if k not in ('olci','aqua','glcd'):values[k].sort(key=lambda r:r[0])
    for k,added in update.get('observations',{}).items():
        rows={r[0]:r for r in values.get(k,[])}
        for r in added:
            if r[0] not in rows or rows[r[0]][1]<r[1]:rows[r[0]]=r
        if rows:values[k]=sorted(rows.values())
    meta=read('field-index').get(str(i),{})
    alpine={}
    if str(i) in read('alpine-index'):
        with zipfile.ZipFile(DATA/'AlgaDoc-alpine.zip') as z:
            for var,entry in read('alpine-index')[str(i)]['series'].items():
                rows=[r for r in json.loads(z.read(var+'/'+str(i))) if r[0]>='2023-01-01']
                alpine[var]=dict(name=entry['name'],unit=entry['unit'],rows=rows+additions(entry,update,var),source=entry['source'])
    context={}
    site=read('water-context').get(str(i),{})
    if site.get('chemistry') or site.get('exchange',{}).get('records'):
        with zipfile.ZipFile(DATA/'AlgaDoc-water-context.zip') as z:
            context=json.loads(z.read(str(i)))
        context['sources']=site.get('chemistry',{}).get('sources',{})
    return dict(lake_id=i,water_context=context,alpine=alpine,alpine_columns=read('alpine')['columns'],alpine_credit=read('alpine')['credit'],field_sources=meta.get('sources',[]),license_notice=meta.get('license_notice'),from_date='2023-01-01',units={'glcd':'mg/m³','olci':'mg/m³ and g/m³','aqua':'°C'},
       satellite_columns=['date_or_composite_end','n','reference_cells','mean','sd'],
       olci_extra=['median','tsm_mean','tsm_sd','tsm_median','scene'],
       field_columns=['date','site','value_or_station_daily_median','unit','depth','depth_unit','method','n','GEMS_quality_if_applicable','GEMS_integrated_if_applicable','sample_id_if_applicable'],series=values)
