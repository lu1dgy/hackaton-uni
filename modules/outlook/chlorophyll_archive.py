"""Count dated chlorophyll observations and actual use without mixing sensor or sampling scales."""
from collections import defaultdict
import csv,json,zipfile
from .forecast import DATA,read
from .archive import day
from .updated import eligibility
from .timeline import summary,rows

def run():
    archive=rows(DATA)
    ids=set(archive)
    issue=read('support')['issued']
    assert {r['issue_UTC'] for r in archive.values()}=={issue}
    t=day(issue)
    series=defaultdict(set)
    good=set()
    eligible=set()
    def add(k,i,d):
        if i not in ids or d<'2023-01-01':return
        assert d<=issue and day(d)<=t
        series[k].add((i,d))
    with zipfile.ZipFile(DATA/'AlgaDoc-measurements.zip')as z:
        for name in z.namelist():
            sensor,i=name.split('/')
            if sensor not in ('olci','glcd')or i not in ids:continue
            for r in json.loads(z.read(name)):
                add(sensor,i,r[0])
                if sensor!='olci':continue
                if eligibility(sensor,day(r[0])+3,r)=='ok':good.add((i,r[0]))
                if eligibility(sensor,t,r)=='ok':eligible.add(i)
    with zipfile.ZipFile(DATA/'AlgaDoc-stations.zip')as z:
        for name in z.namelist():
            if name.startswith('chlorophyll/'):
                for r in json.loads(z.read(name)):add('WQP',name.split('/')[1],r[0])
    with zipfile.ZipFile(DATA/'AlgaDoc-GEMS-recent.zip')as z:
        for i in z.namelist():
            for r in json.loads(z.read(i)):
                if r[2]=='Chl-a':add('GEMS',i,r[0])
    with zipfile.ZipFile(DATA/'AlgaDoc-field-samples.zip')as z:
        for i in z.namelist():
            for r in json.loads(z.read(i)):
                if r['metric']=='chlorophyll':
                    add('station_centre' if r.get('station_kind')=='station_center_only'else 'field',i,r['date'])
    with zipfile.ZipFile(DATA/'AlgaDoc-alpine.zip')as z:
        for name in z.namelist():
            product,i=name.split('/')
            if product=='chla':
                for r in json.loads(z.read(name)):add('Alplakes_OC3',i,r[0])
    collections=('olci','glcd','Alplakes_OC3','WQP','GEMS','field','station_centre')
    all_days=set().union(*(series[s]for s in collections))
    direct=set().union(*(series[s]for s in collections[:-1]))
    actual_field=set().union(*(series[s]for s in ('WQP','GEMS','field')))
    recent={(i,d) for i,d in all_days if 0<=t-day(d)<=30}
    def stats(items):
        return dict(**summary(items),countries=len({archive[i]['country']for i,d in items if archive[i]['country']}))
    dates=defaultdict(set)
    for i,d in all_days:dates[i].add(d)
    y=range(2023,int(issue[:4])+1)
    months=(len(y)-1)*12+int(issue[5:7])
    forecasts=read('GLCD-updates')
    report={'issued':issue,'scope':'Unique lake and date in the released chlorophyll-a series. Satellite, field and approximate station locations remain separate. Dates do not imply equivalence or publication by that date. Counts exclude undated summaries, optical indices, temperature, levels and non-chlorophyll samples.',
            'all':stats(all_days),'without_station_centres':stats(direct),'field_without_centres':stats(actual_field),
            'sources':{s:stats(series[s])for s in collections},'recent':stats(recent),
            'annual':{year:stats({(i,d)for i,d in all_days if d.startswith(str(year))})for year in y},
            'olci_screen':{'scope':'At least 3 cells and 25% of sampled grid. Chlorophyll-a 0.01–300 mg/m3. Operational age 3–30 days. No cross-product transfer implied.',
                           'all':stats(good),'current_lakes':len(eligible)},
            'no_record':len(ids-set(dates)),'continuous_months':sum(len({d[:7] for d in a})==months for a in dates.values()),
            'horizons':{}}
    dates_by_source=defaultdict(set)
    for s in collections:
        for i,d in series[s]:dates_by_source[i,s].add(d)
    for h in ('14','30'):
        main={k for k,r in archive.items() if r['p'+h]}
        glcd={i for i,spec in forecasts.items() if i in ids and spec.get(h,{}).get('since_2023_days',0)>0}
        primary={i for i in main if archive[i]['product'+h]=='GLCD250-MOD'}
        report['horizons'][h]={'primary_total':len(main),'olci_eligible_with_primary':len(eligible&main),
            'olci_input':sum(r['mode'+h]=='olci'for r in archive.values()),
            'glcd_post2022_primary':len(primary&glcd),'glcd_post2022_secondary':len(glcd-primary)}
        assert len(primary&glcd)==read('support')['counts'].get('glcd_2023_primary_'+h,0)
    with (DATA/'AlgaDoc-chlorophyll.csv').open('w',encoding='utf-8-sig',newline='')as f:
        out=csv.writer(f)
        out.writerow(['HydroLAKES','country','issue','first','last','unique_lake_days','months_without_chlorophyll',
            *['days_'+str(a)for a in y],*[s+'_days'for s in collections],'olci_latest','olci_eligible_now',
            'primary14','primary30','olci_input14','olci_input30','glcd_new_days14','glcd_new_days30'])
        for i in sorted(ids,key=int):
            r=archive[i];ds=dates.get(i,set())
            out.writerow([i,r['country'],issue,min(ds,default=''),max(ds,default=''),len(ds),months-len({a[:7]for a in ds}),
                *[sum(d.startswith(str(year))for d in ds)for year in y],*[len(dates_by_source[i,s])for s in collections],
                max(dates_by_source[i,'olci'],default=''),int(i in eligible),r['product14'],r['product30'],
                int(r['mode14']=='olci'),int(r['mode30']=='olci'),
                *[forecasts.get(i,{}).get(h,{}).get('since_2023_days',0)for h in ('14','30')]])
    (DATA/'AlgaDoc-chlorophyll.json').write_text(json.dumps(report,indent=1,allow_nan=False))
    print(report['all'],report['olci_screen']['current_lakes'],report['horizons'])
if __name__=='__main__':run()
