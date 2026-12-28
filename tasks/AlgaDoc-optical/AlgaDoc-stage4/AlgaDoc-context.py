"""Independent retrospective date joins with metrics 9 and 10. No feature generation."""
import collections,datetime as dt,gzip,json,math
from zoneinfo import ZoneInfo
from pathlib import Path

NAME='AlgaDoc-optical-context.csv.gz'
def inspect(s,op,w,h,dest,prior=None):
    sources={}
    def product(filename):
        name=f'AlgaDoc-{filename}.json.gz'
        if prior:
            raw=(w/('AlgaDoc-'+prior['sources'][name]+'.json.gz')).read_bytes()
            op.check(op.digest(raw)==prior['sources'][name],'hydrology_hash')
        else:
            raw=(s.DATA/name).read_bytes()
            pinned=w/('AlgaDoc-'+op.digest(raw)+'.json.gz')
            if not pinned.exists():op.atomic(pinned,raw)
        sources[name]=op.digest(raw)
        return json.loads(gzip.decompress(raw))
    levels,depths=product('levels'),product('contrasts')
    op.check(levels['columns'][:3]==['date','source_hhmm','cycle'],'level_schema')
    op.check(levels['issued']<=h['as_of'],'future_levels')
    result=[]
    keys=set()
    def add(kind,site,lake,day,stamp,basis,provider,provisional='',radius=''):
        k=(kind,site,lake,day,stamp)
        op.check(k not in keys,'duplicate_hydrology_link')
        keys.add(k)
        result.append(dict(metric=kind,source=provider,hydrolakes=lake,observation_key=site,
             satellite_date_utc=day,measurement_date=stamp,date_basis=basis,provisional=provisional,
             station_radius_m=radius,usage='retrospective_only'))
    overlap={'9':[],'10':[]}
    for lake in h['lakes']:
        if not lake['days']:continue
        i=str(lake['hydrolakes'])
        if i not in levels['lakes'] and i not in depths:continue
        root,relative=lake['polygon'].split('/',1)
        feature=json.loads(((op.RAW if root=='research' else op.CACHE)/relative).read_bytes())
        op.check(str(feature['attributes']['Hylak_id'])==i,'hydrology_id')
        by={r['date']:r for r in lake['days']}
        if i in levels['lakes']:
            overlap['9'].append(int(i))
            for track in levels['lakes'][i]['series']:
                for r in track['rows']:
                    op.check(str(op.DAY(r[0]))==r[0] and r[0]<levels['cutoff_exclusive'] and r[0]<=h['as_of'],'future_height')
                    if r[0] not in by:continue
                    op.check(math.isfinite(float(r[3])) and r[6] in (0,1),'height')
                    site='/'.join(map(str,(track['target'],track['pass_no'],r[2])))
                    add(9,site,i,r[0],r[0],'product_date_only','NASA USDA GWM',r[6])
        if i in depths:
            overlap['10'].append(int(i))
            for r in depths[i]:
                op.check(str(op.DAY(r['date']))==r['date'] and r['date']<=h['as_of'],'future_contrast')
                op.check(r['upper_m']<r['lower_m'] and abs(r['upper_c']-r['lower_c']-r['delta_c'])<.011,'contrast')
                if r['tz']=='local' and r['country']=='Australia':
                    zone=ZoneInfo('Australia/Sydney')
                elif r['tz']=='+02:00':zone=dt.timezone(dt.timedelta(hours=2))
                else:zone=s.local_zone(r)
                if not zone:continue
                for d,row in by.items():
                    if abs((op.DAY(d)-op.DAY(r['date'])).days)>1:continue
                    # A local calendar day requires product timestamps, not release dates.
                    if not row['source'].startswith('optical/'):continue
                    raw=json.loads(gzip.decompress((op.CACHE/row['source'][8:]).read_bytes()))
                    times=[dt.datetime.fromisoformat(m['datetime'])for m in raw['metadata']]
                    if {str(x.astimezone(zone).date()) for x in times}!={r['date']}:continue
                    if not s.contains(feature,[(r['lon'],r['lat'])])[0]:continue
                    site=op.digest(op.pack([r['station'],r['ids']]))
                    add(10,site,i,d,r['date'],'local_calendar_day',r['source'],radius=r.get('station_radius_m',''))
    columns='metric source hydrolakes observation_key satellite_date_utc measurement_date date_basis provisional station_radius_m usage'.split()
    s.table(dest/NAME,result,columns)
    return dict(sources=sources,intersecting_ids=overlap,links={str(k):sum(r['metric']==k for r in result)for k in (9,10)},
        days={str(k):len({(r['hydrolakes'],r['satellite_date_utc']) for r in result if r['metric']==k}) for k in (9,10)},
        all_measurement_days=len({(r['hydrolakes'],r['satellite_date_utc'])for r in result}))
