"""AlgaDoc probabilities, local support, and separately dated environmental evidence."""
import datetime as dt
import zipfile,json,gzip,math
from functools import lru_cache
import numpy as np
from .sources import CACHE,DATA,DAILY
from .features import NAMES,STATIC,WX,HORIZONS,build,bounds,weather_array,MIN_REF
from .archive import day,iso,load
from .score import predict
from .spatial import utc
from .prepare import held
from .ndci import attach as attach_ndci
from .enso import attach as attach_enso
from .level_effect import attach as attach_level

@lru_cache(80)
def read(name):
    path=DATA/('AlgaDoc-'+name+'.json')
    if path.exists():return json.loads(path.read_text())
    return json.loads(gzip.decompress(path.with_suffix('.json.gz').read_bytes()))

def models():
    out=read('water-models')
    if (DATA/'AlgaDoc-weather-models.json.gz').exists():return {**out,**read('weather-models')}
    return out

def ensemble(payload,date,h):
    # Quantiles of member-wise weekly statistics, never quantiles of different days pooled together.
    d=payload['daily']
    dates=[iso(day(date)+h+i) for i in range(7)]
    if not set(dates)<=set(d['time']): return None
    idx=[d['time'].index(x) for x in dates]
    result={}
    for var in DAILY:
        members=[]
        for k in [var]+[var+f'_member{i:02d}' for i in range(1,51)]:
            if k not in d:continue
            v=np.array([d[k][i] for i in idx],float)
            if not np.isfinite(v).all():continue
            if var==DAILY[5]:
                members.append(np.exp(1j*np.deg2rad(v)).mean())
            else:
                members.append(v.sum() if var in (DAILY[3],DAILY[4]) else v.mean())
        if len(members)<10:continue
        if var==DAILY[5]:
            m=np.mean(members)
            result[var]=dict(n=len(members),from_deg=round(float(np.angle(m,deg=True)%360),1) if abs(m)>=.2 else None,
                             coherence=round(float(abs(m)),3))
        else:result[var]=dict(n=len(members),p10_p50_p90=np.percentile(members,[10,50,90]).round(2).tolist())
    # Pair daily speed and dominant direction within each member before summarising.
    # This directional index approximates wind exposure. It cannot resolve intraday transport.
    vectors=[]
    for suffix in ['']+[f'_member{j:02d}' for j in range(1,51)]:
        speed_key=DAILY[2]+suffix
        angle_key=DAILY[5]+suffix
        if speed_key not in d or angle_key not in d:continue
        speed=np.asarray([d[speed_key][i] for i in idx],float)
        angle=np.asarray([d[angle_key][i] for i in idx],float)
        if not ((speed>=0)&np.isfinite(speed)&(angle>=0)&(angle<=360)).all():continue
        towards=-speed*np.exp(1j*np.deg2rad(angle))
        avg=towards.mean()
        vectors.append([round(float(avg.imag),5),round(float(avg.real),5)])
    if len(vectors)>=10:result['weekly_wind_index']=dict(east_north_ms=vectors,n=len(vectors))
    return result or None

def pct(score):
    return {k:score[k] for k in ('n','lakes','auc','brier','season_brier','skill','ap','rate')}

@lru_cache(1)
def archive():
    return zipfile.ZipFile(DATA/'AlgaDoc-water.zip')

@lru_cache(1)
def water_observations():
    return zipfile.ZipFile(DATA/'AlgaDoc-measurements.zip')

def olci_history(i):
    z=water_observations()
    key='olci/'+str(i)
    return json.loads(z.read(key)) if key in z.NameToInfo else []

def evaluate(i,date,weather=None,climate=None,spatial=None,update=None,*,live_enso=False):
    date=str(date)
    when=day(date)
    if not day('2021-01-01')<=when<=day(utc().isoformat()):raise ValueError('Issue date outside supported range')
    meta=read('lakes').get(str(i))
    a=load(archive(),i)
    history=a[a[:,0]<=when-2]
    result=dict(lake_id=i,issued=date,scope='lake',windows=[],archive=meta,weather_status='unavailable',
                target='Weekly median satellite chlorophyll-a > local 2002–2016 daily P80')
    if len(history):
        row=history[-1]
        result['latest_water']=dict(date=iso(row[0]),days_old=int(when-row[0]),chl=row[1],temp=row[2],turbidity=row[3],sd=row[4:7].tolist(),coverage=row[7:].tolist())
        result['history_days']=len(history)
    result['replay']=when<day(utc().isoformat())
    if result['replay']:
        spatial=None
    live_power=(update or {}).get('power') or {}
    if live_power.get('issued')!=date or result['replay']:live_power={}
    anomaly=None
    if not result['replay']:
        anomaly=live_power.get('anomaly') or read('power-anomalies').get(str(i),{}).get(date)
        from .live import merge
        from .updated import apply,olci_comparison
        obs0=read('observation-index').get(str(i),{})
        result['water_since_2023']=merge(obs0,update or {})
        recent=olci_comparison(when,result['water_since_2023'].get('olci',{}),lambda:olci_history(i))
        if recent:result['olci_comparison']=recent
        result['field_since_2023']=read('stations').get(str(i),{})
        result['source_checks']={k:v[str(i)]for k,v in read('agreements').items() if str(i) in v}
        if (DATA/'AlgaDoc-insitu.json.gz').is_file():
            result['field_archive']=read('insitu').get(str(i),{})
    if weather:
        result.update(weather_status='ecmwf_ec46',weather_grid=[weather['latitude'],weather['longitude']])
    obs=climate['daily'] if climate else None
    if obs:
        w=weather_array(obs,np.array([when]))[0]
        if np.isfinite(w).all():
            result.update(era5=dict(start=iso(when-34),end=iso(when-7),grid=[climate['latitude'],climate['longitude']],values=dict(zip(WX,w.round(4).tolist()))))
    artifacts=models()
    for h in HORIZONS:
        output=dict(lead=h,start=iso(when+h),end=iso(when+h+6),status='no_history' if not meta else 'insufficient_reference')
        result['windows'].append(output)
        if weather:output['ensemble']=ensemble(weather,date,h)
        r=build(history,meta,[when],h,obs) if meta else None
        if not r:continue
        X,ok,p80,count=r
        output.update(p80=round(p80,5),ref_days=int(count[0]))
        if not ok[0]:
            output['status']='sparse_season'
            continue
        features=dict(zip(NAMES,X[0]))
        mode='recent' if math.isfinite(features['chl_ratio']) else 'season'
        key=mode+str(h)
        score=read('water-scores')[key]
        output.update(status='ok',mode=mode,probability=round(predict(artifacts[key],features),5),
                      season_baseline=round(features['season_rate'],5),validation=pct(score['space_time']),
                      spatial_holdout=held(*meta[:2]),season_chl=round(features['season_chl_ratio']*p80,2),
                      season_turbidity=round(features['season_turbidity'],2),season_temperature=round(features['season_temp'],2))
        output['rolling_baseline']=round(float(features['recent_season_rate']),5)
        output['benchmark']=pct(read('benchmarks')[str(h)][mode+'_geographic'])
        output['local_test']=read('local-scores').get(str(i),{}).get(key)
        if mode=='season':
            rolling=read('benchmarks')[str(h)]['rolling_geographic']
            output.update(method='Rolling seasonal frequency',season_model=output['probability'],
                          probability=output['rolling_baseline'],validation=pct(rolling),benchmark=pct(rolling),
                          season_model_test=output['local_test'],local_test=None)
        if not result['replay'] and mode=='season':
            apply(read('transfer'),result['water_since_2023'],features,when,output)
            if output['mode']!='season':output.pop('method',None)
            if (DATA/'AlgaDoc-relative.json').exists():
                from .relative import apply_relative
                apply_relative(read('relative').get(str(h),{}),read('relative-history').get(str(i),[]),
                               when,result['water_since_2023'],output)
            from .water_weather import forecast as properties
            properties(features,anomaly,when,output,read('water-weather'))
            weather_temperature=output.get('water_forecasts',{}).get('temperature')
            if weather_temperature and weather_temperature.get('source')=='NASA POWER':
                audit=read('season-check')
                check=audit['temperature'+str(h)]
                if not check['prior_weather_ok'] or audit['issued']!=date:
                    # Keep this reference outside the operational predictions and their counts.
                    del output['water_forecasts']['temperature']
                    if not output['water_forecasts']:del output['water_forecasts']
                    test=check['season_geographic']
                    output['temperature_reference']=dict(
                        value=weather_temperature['baseline'],unit='°C',method='Lakes_cci seasonal reference',
                        target=weather_temperature['target'],checked=audit['issued'],
                        reason='seasonal_validation' if not check['prior_weather_ok'] else 'season_check_expired',
                        n=test['n'],lakes=test['lakes'],gap_days=check['gap'],
                        seasonal_mae=test['seasonal'],weather_mae=test['prior_weather'])
        if 'era5' in result and 'weather'+str(h) in artifacts:
            key='weather'+str(h)
            output['weather_experiment']=dict(probability=round(predict(artifacts[key],features),5),
                                              validation=pct(read('weather-scores')[key]['space_time']))
        if spatial and spatial.get('thermal') and mode=='season':
            temp=spatial['thermal'][0]
            age=when-day(temp['date'])
            if 2<=age<=30:
                features.update(temp_age=age,temperature=temp['p10_p50_p90'][1],temperature_anomaly=temp['p10_p50_p90'][1]-features['season_temp'])
                output['thermal_experiment']=dict(probability=round(predict(artifacts['thermal'+str(h)],features),5),
                           sensor='Landsat median replacing CCI mean, transfer unvalidated',age=age)
        if result['replay'] and when+h+6<=day('2022-12-31'):
            y,n=bounds(a,np.array([when]),h)
            if n[0]:
                output['observed']=dict(median=float(y[0]),days=int(n[0]),exceeded=bool(y[0]>p80))
    if not result['replay']:
        from .watertrend import operational
        from .align import align
        from .anomalies import probability
        result['gems']=read('GEMS-index').get(str(i),{})
        result['aqua_outlook']=[a for a in read('aqua-next').get(str(i),[])if a['issued']==date]
        if live_power.get('aqua'):
            from .aqua_model import predict as estimate_aqua
            reports=read('aqua-trial')
            wx={}
            for h,v in live_power['aqua'].items():
                aqua_history_count=reports[h].get('eligible_history',{}).get(str(i),0)
                if aqua_history_count>=3:wx[h]=dict(v,history=aqua_history_count)
            newer=estimate_aqua(reports,wx,result['water_since_2023'],date,None)
            if newer:result['aqua_outlook']=newer
        profiles=read('contrasts').get(str(i))
        if profiles:
            result['paired_depths']=profiles
            station=read('flow-sites').get(str(i))
            if station:
                result['additional_site']=station[:4]
                result['station_location']=dict(station=station[4],datum=station[5],lat=station[0],lon=station[1])
        levels=read('levels')
        track=levels['lakes'].get(str(i))
        if track:
            result['level_tracks']=dict(**track,credit=levels['credit'],columns=levels['columns'],availability=levels['availability'])
        result['temperature_layers']=read('temperature-layers').get(str(i),[])
        checks=read('test-index').get(str(i))
        if checks:
            result['toxin_monitoring']=checks
            if not meta and 'marker' in checks:result['additional_site']=checks['marker']
        stations=read('field-index').get(str(i))
        if stations:
            result['station_archive']=stations
            if not meta:result['additional_site']=[stations['y'],stations['x'],stations['country'],stations['name']]
        dated=read('dated-taxa')
        occurrence=dated['lakes'].get(str(i))
        if occurrence:
            result['taxon_summary']=dict(**occurrence,as_of=dated['as_of'],geometry=dated['geometry'],
                attribution={code:dated['sources'][code] for code in occurrence['sources']})
        if str(i) in dated['plant_sources']:
            result['water_supply_link']=dated['plant_sources'][str(i)]
        marker=dated['markers'].get(str(i))
        if marker and not meta and 'additional_site' not in result:
            result['additional_site']=[marker['lat'],marker['lon'],marker['country'],marker['name']]
            result['map_reference']=marker
        alpine=read('alpine-index').get(str(i))
        if alpine:
            from .alpine_live import extend
            alpine=extend(alpine,update)
            credit=read('alpine')
            result['alpine']=dict(**alpine,credit=credit['credit'],license=credit['license'],columns=credit['columns'])
            loc=alpine['location']
            if not meta:result.setdefault('additional_site',[loc['lat'],loc['lon'],loc['country'],loc['name']])
        simulation=read('modelled-water').get(str(i))
        if simulation:
            info=read('flow-audit')
            result['hydrodynamics']=dict(**simulation,as_of=info['issued'],type='modelled',active=info['issued']==date,
                model_input=False,credit=info['credit'],source=info['source'],scope=info['scope'],run_initialization_utc=None)
            loc=simulation['location']
            if not meta:result.setdefault('additional_site',[loc['lat'],loc['lon'],loc['country'],loc['name']])
        context=read('water-context').get(str(i))
        if context:
            if 'exchange' in context:result['water_exchange']=context['exchange']
            if 'chemistry' in context:
                loc=context['location']
                result['chemistry']=dict(**context['chemistry'],model_input=False)
                if not meta:
                    result.setdefault('additional_site',[loc['lat'],loc['lon'],loc['country'],loc['name']])
                    if result['additional_site'][:2]==[loc['lat'],loc['lon']]:
                        result['location_role']=loc['role']
        result['surveys']=read('survey-index').get(str(i),{})
        optical=read('optical-history').get(str(i))
        if optical:
            result['optical_history']=optical
            if not spatial and (DATA/f'AlgaDoc-spatial-{i}.json').exists():
                spatial=read(f'spatial-{i}')
        if i==1261:result['regional_flow']=read('regions')['Geneva']
        if i==16:result['field_campaigns']=read('Victoria-audit')
        operational(history,when,result['water_since_2023'],result['windows'],read('water-trends'))
        aligned=align(history,when,result['water_since_2023'],read('alignment'))
        if aligned:result['comparability_estimates']=aligned
        supplemental=read('more-lakes').get(str(i))
        if not (supplemental or meta) and optical:
            name,country,lat,lon=read('optical-sites')[str(i)]
            result['additional_site']=[lat,lon,country,name]
        result['power_history']=live_power.get('summary') or read('power-summary').get(str(i))
        if meta or supplemental:
            from .secondary import look
            if not meta:result['additional_site']=supplemental
            series=live_power.get('window') or read('power-window').get(str(i))
            result['glcd_outlook']=look(i,when,result['windows'],meta or supplemental,series)
            products=set(w.get('product','Lakes_cci') for w in result['windows'] if w['status']=='ok')
            result['products']=sorted(products)
            if len(products)>1:result['target']='Weekly median satellite chlorophyll-a > product-specific local 2002–2016 daily P80'
            if anomaly:
                for w in result['windows']:
                    if w.get('mode')!='season':continue
                    source='glcd' if w.get('product')=='GLCD250-MOD' else 'cci'
                    assessment=read('anomalies').get(source+str(w['lead']),{})
                    if 'weights' not in assessment:continue
                    p=probability(w['rolling_baseline'],anomaly,assessment['weights'])
                    w['atmospheric_update']=dict(probability=round(p,5),used=assessment['enabled'],from_date=iso(when-32),through=iso(when-5))
                    if assessment['enabled']:
                        w.update(mode='atmosphere',method='Seasonal + NASA POWER departures',input_date=iso(when-5),input_age=5,
                                 probability=round(p,5),local_test=None,validation=pct(assessment['geographic']),benchmark=pct(assessment['geographic']))
        for w in result['windows']:
            if w.get('mode')!='season':continue
            product=w.get('product','Lakes_cci')
            end=((result.get('glcd_outlook') or {}).get('end') if product=='GLCD250-MOD'
                 else result.get('latest_water',{}).get('date'))
            if not end:continue
            reference=read('history-age')[product][str(w['lead'])]
            w['history_check']=dict(**reference,last_archive_day=end,age_days=when-day(end),live_score=None)
    # Level corrections are conditional on the selected product and actual input mode.
    # ENSO scenarios always start at the published (possibly level-adjusted) risk.
    attach_level(result)
    attach_enso(result, live=live_enso)
    attach_ndci(result,read('point'),read('optical-history').get(str(i)),read('optical-audit')['as_of'],spatial)
    if spatial:result['spatial']=spatial
    return result
