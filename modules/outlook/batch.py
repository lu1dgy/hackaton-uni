"""Produce one dated local outlook for every index entry, preserving unsupported cases."""
import csv,json,gzip,zipfile,datetime as dt
from collections import Counter
from .forecast import evaluate,read,day,iso,utc,DATA,CACHE
from .spatial import from_cache,lake
from .sources import meteo
from .evidence import evidence
from .archive import load
from .enso import Portable, CSV_HEADER, csv_fields
from . import level_effect

SITES=(1414,9,78,1261,1282,792,11,16)
ASSETS=DATA.parents[2]/'design/globe/assets'
def weather_cache(i,date,live=False):
    m=read('lakes')[str(i)]
    def get(prefix):
        p=CACHE/f'{prefix}_{i}.gz'
        if p.exists():
            a=json.loads(gzip.decompress(p.read_bytes()))
            d=a['daily']['time']
            if (prefix=='now' and d[-1]==iso(day(date)-7)) or (prefix=='ec46' and d[0]==date):return a
        if live:
            try:
                a=meteo(*m[:2],*([] if prefix=='ec46' else [iso(day(date)-34),iso(day(date)-7)]))
                p.write_bytes(gzip.compress(json.dumps(a).encode(),mtime=0))
                return a
            except Exception:return None
    return get('ec46'),get('now')

def snapshots(date,live=False,keep_spatial=False):
    examples={}
    for i in SITES:
        p=CACHE/f'p{i}'
        if p.exists():feature=json.loads(p.read_text())
        else:
            feature=lake(i=i)
            p.write_text(json.dumps(feature))
        sp=DATA/f'AlgaDoc-spatial-{i}.json'
        if not keep_spatial and ((CACHE/f'frame{i}_s2').exists() or (CACHE/f'frame{i}_ls').exists()):
            spatial=from_cache(i)
            sp.write_text(json.dumps(spatial,separators=(',',':')))
        else:spatial=read(f'spatial-{i}') if sp.exists() else None
        ec,era=weather_cache(i,date,live)
        row=evaluate(i,date,ec,era,spatial)
        row['evidence']=evidence(i,feature)
        examples[i]=row
    return examples

def add_ndci(payload):
    """Include stations and lake medians offline even for lakes without a full example."""
    from .ndci import attach
    points = read('point')
    optical = read('optical-history')
    archive_date = read('optical-audit')['as_of']
    examples = {str(i): item for i, item in payload['examples'].items()}
    ids = set(optical) | {str(p['lake_id']) for p in points.values()} | set(examples)
    reviews = {}
    for key in sorted(ids & payload['catalogue'].keys(), key=int):
        row = examples.get(key) or dict(lake_id=int(key), issued=payload['issued'])
        spatial = row.get('spatial')
        if not spatial and (DATA/f'AlgaDoc-spatial-{key}.json').is_file():
            spatial = read(f'spatial-{key}')
        attach(row, points, optical.get(key), archive_date, spatial)
        if key not in examples and 'ndci_review' in row:
            reviews[key] = row['ndci_review']
    payload['ndci_reviews'] = reviews


def save_atlas(payload):
    from .solutions import build as build_solutions
    from .transit_observations import save as save_transit
    add_ndci(payload)
    save_transit(payload['issued'],payload['catalogue'])
    solutions=build_solutions(payload['issued'],payload['catalogue'])
    (ASSETS/'AlgaDoc-solutions.json').write_text(json.dumps(solutions,ensure_ascii=False,separators=(',',':'),allow_nan=False),encoding='utf-8')
    (ASSETS/'AlgaDoc-outlook.json').write_text(json.dumps(payload,ensure_ascii=False,separators=(',',':'),allow_nan=False))


def publish(live=False,keep_spatial=False):
    date=utc().isoformat()
    index=dict(read('lakes'))
    names=dict(read('names'))
    for k,a in read('more-lakes').items():
        ref=read('GLCD-archive').get(k)
        if not ref:continue
        index[k]=[*a[:3],ref[0],None,ref[0],ref[1],ref[2]]
        names[k]=a[3:]
    for k,(name,country,lat,lon) in read('optical-sites').items():
        if k not in index:
            index[k]=[lat,lon,country,0,None,0,None,None]
            names[k]=[name,country]
    for k,a in read('field-index').items():
        if k not in index:
            index[k]=[a['y'],a['x'],a['country'],0,None,0,None,None]
            names[k]=[a['name'],a['country']]
    for k,(lat,lon,country,name,*_) in read('flow-sites').items():
        if k not in index:
            index[k]=[lat,lon,country,0,None,0,None,None]
            names[k]=[name,country]
    for k,test in read('test-index').items():
        if 'marker' in test and k not in index:
            lat,lon,country,name=test['marker']
            index[k]=[lat,lon,country,0,None,0,None,None]
            names[k]=[name,country]
    dated=read('dated-taxa')
    supplementary={}
    for k,m in dated['markers'].items():
        if k not in index:
            index[k]=[m['lat'],m['lon'],m['country'],0,None,0,None,None]
            names[k]=[m['name'],m['country']]
            supplementary[k]='Plant source' if k in dated['plant_sources'] else 'Taxon records'
    for k,item in read('alpine-index').items():
        if k in index:continue
        m=item['location']
        index[k]=[m['lat'],m['lon'],m['country'],0,None,0,None,None]
        names[k]=[m['name'],m['country']]
        supplementary[k]='Alplakes'
    for k,item in read('modelled-water').items():
        if k in index:continue
        m=item['location']
        index[k]=[m['lat'],m['lon'],m['country'],0,None,0,None,None]
        names[k]=[m['name'],m['country']]
        supplementary[k]='Alplakes model'
    for k,item in read('water-context').items():
        if k in index or 'chemistry'not in item:continue
        m=item['location']
        index[k]=[m['lat'],m['lon'],m['country'],0,None,0,None,None]
        names[k]=[m['name'],m['country']]
        supplementary[k]='Chemistry station'
    if not (set(dated['lakes'])|set(dated['plant_sources']))<=index.keys():
        raise ValueError('Dated records have no verified catalogue coordinates')
    global_rows={}
    levels={}
    scores=Counter(temperature_14=0,temperature_30=0,temperature_reference_14=0,temperature_reference_30=0)
    climate=Portable()
    scores['enso_groups_worse']=sum(
        bool(r['test'] and r['test']['brier']>r['test']['baseline_brier'])
        for r in read('enso-test')['groups'].values())
    temperatures={14:set(),30:set()}
    with (DATA/'AlgaDoc-outlook.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f,lineterminator='\n')
        writer.writerow(['hydrolakes','name','country','lat','lon','raw_days','quality_days','issue_UTC','baseline_p80_mg_m3','week14_start','week14_end','p14','status14','week30_start','week30_end','p30','status30','last_joint_CCI_day','mode14','input14','mode30','input30','last_OLCI','last_Aqua','last_GLCD','last_in_situ_turbidity','product14','product30','reference_p80_day30','history_source',*CSV_HEADER,*level_effect.CSV_HEADER])
        for i,meta in index.items():
            item=evaluate(int(i),date)
            if 'level_forecast' in item:
                record=levels[i]=item['level_forecast']
                scores['level_series']+=1
                scores['level_candidate_any']+=int(any(v['candidate'] is not None for v in record['windows']))
                scores['level_applied_any']+=int(any(v['applied'] for v in record['windows']))
                for v in record['windows']:
                    scores['level_'+str(v['lead'])+'_'+v['status']]+=1
            climate.add(item,scores)
            a,b=item['windows']
            name,country,*_=names.get(i,[None,meta[2]])
            if i=='1414': name='Kinneret / Tiberias'
            name=(name or '').strip() or 'Lake '+i
            if name.lstrip().startswith(('=','-','+','@')):name="'"+name
            p80=a.get('p80')
            last=item.get('latest_water',{}).get('date')
            details=[name,country or meta[2],meta[0],meta[1],meta[3],meta[5],p80,a.get('probability'),b.get('probability'),a['status'],b['status'],last]
            updated=item.get('water_since_2023',{})
            sites=item.get('field_since_2023',{})
            extra=[a.get('mode'),a.get('input_date'),b.get('mode'),b.get('input_date'),
                   *[updated.get(k,{}).get('end')for k in ('olci','aqua','glcd')],sites.get('turbidity',{}).get('through')]
            products=[w.get('product','Lakes_cci') if w['status']=='ok' else None for w in (a,b)]
            source='Lakes_cci' if i in read('lakes') else 'GLCD250-MOD' if i in read('GLCD-archive') else 'Sentinel-2' if i in read('optical-sites') else 'DAERA' if i in read('test-index') and 'marker' in read('test-index')[i] else supplementary.get(i,'Field')
            extra.extend([*products,b.get('p80'),source])
            global_rows[i]=details+extra[:4]+extra[-4:]
            for secondary in (item.get('glcd_outlook')or{}).get('windows',[]):
                rec=secondary.get('archive_update')
                if not rec or not rec['since_2023_days']:continue
                lead=str(secondary['lead'])
                route='primary' if secondary['primary'] else 'additional'
                scores['glcd_2023_'+route+'_'+lead]+=1
                if rec['season']!=rec['season_before_2023']:scores['glcd_2023_changed_'+route+'_'+lead]+=1
            forecasts=item.get('aqua_outlook',[])
            scores['aqua_temperature_any']+=int(bool(forecasts))
            for forecast in forecasts:scores['aqua_temperature_'+str(forecast['lead'])]+=1
            scores['temperature_reference_any']+=int(any('temperature_reference' in w for w in (a,b)))
            for w in (a,b):
                if 'temperature_reference' in w:scores['temperature_reference_'+str(w['lead'])]+=1
            scores['fresh_any']+=int(any(w.get('input_date')for w in (a,b)))
            has_recent=any(w.get('input_date') for w in (a,b))
            has_enso=any(w['enso']['applied'] for w in (a,b))
            scores['season_only']+=int(any(w.get('mode')=='season' for w in (a,b)) and not (has_recent or has_enso))
            scores['enso_without_recent']+=int(has_enso and not has_recent)
            scores['unavailable']+=int(all(w['status']!='ok' for w in (a,b)))
            for w in (a,b):
                for prop in w.get('water_forecasts',{}):
                    if prop=='temperature':temperatures[w['lead']].add(i)
                    scores[prop+'_'+str(w['lead'])]+=1
            scores['water_used']+=int(any(w.get('mode') in ('olci','aqua','glcd','recent') for w in (a,b)))
            scores['property_forecasts']+=int(any(w.get('water_forecasts') for w in (a,b)))
            writer.writerow([i,*details[:6],date,p80,a['start'],a['end'],details[7],details[9],b['start'],b['end'],details[8],details[10],last,*extra,*csv_fields(item),*level_effect.csv_fields(item)])
            for w in [a,b]:
                if w['status']=='ok':scores[str(w['lead'])+'_'+w.get('product','Lakes_cci')]+=1
            scores['both']+=int(a['status']==b['status']=='ok')
            for v in [a,b]:scores[str(v['lead'])+'_'+v['status']]+=1
            for w in [a,b]:
                if 'mode' in w:scores[str(w['lead'])+'_'+w['mode']]+=1
            if len(global_rows)%1000==0:print(len(global_rows))
    from .timeline import update
    growth=update(scores,date,temperatures)
    print(scores)
    (DATA/'AlgaDoc-support.json').write_text(json.dumps(dict(issued=date,counts=scores),indent=2))
    payload=dict(issued=date,counts=scores,catalogue=global_rows,examples=snapshots(date,live,keep_spatial),monitoring=read("observation-audit"),coverage=read("coverage"),regional=read("regions"),field_audit=read("in-situ-audit")["bristol"])
    payload.update(climate.export(date))
    payload['level_forecasts']=levels
    payload.update(taxon_by_lake=dated['lakes'],taxon_coverage=dated['totals'],plant_sources=dated['plant_sources'])
    payload.update(growth=growth,regional_archives=read('surveys'),victoria=read('Victoria-audit'))
    save_atlas(payload)


if __name__=='__main__':
    import sys
    if sys.argv[1:] == ['--ndci-only']:
        save_atlas(json.loads((ASSETS/'AlgaDoc-outlook.json').read_bytes()))
    else:
        publish('--live' in sys.argv,'--keep-spatial' in sys.argv)
