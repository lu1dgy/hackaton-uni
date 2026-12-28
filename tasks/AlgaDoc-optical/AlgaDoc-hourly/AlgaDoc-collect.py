"""Pinned USGS OGC collections for AlgaDoc. Single serial reader, no access keys."""
import importlib,json,sys
x=importlib.import_module('AlgaDoc-http')
BASE='https://api.waterdata.usgs.gov/ogcapi/v0/collections/'
URL=BASE+'time-series-metadata/items?parameter_code=32321&statistic_id=00011&limit=5000&f=json'
DATES=(2024,2023,2025,2026)
SITES=['07144790','391259097001800','403859074555201','421935121551200','295826095082200','294643095035200',
       '04236000','142063398','400853105563701']
def catalogue(offline=True):
    a=json.loads(x.get('catalogue-32321.json',URL,2300000,offline))['features']
    ids=sorted({r['properties']['monitoring_location_id']for r in a if r['properties']['begin_utc'] and r['properties']['end_utc']>='2023-01'})
    loc=BASE+'monitoring-locations/items?id='+','.join(ids)+'&limit=500&f=json'
    sites=json.loads(x.get('rfu-location.json',loc,1000000,offline))['features']
    by={r['properties']['id']:r for r in sites}
    plan={}
    for number in SITES:
        key='USGS-'+number
        row,=[r['properties'] for r in a if r['properties']['monitoring_location_id']==key and r['properties']['end_utc']
              and r['properties']['end_utc']>='2023']
        assert by[key]['properties']['site_type_code']=='LK'
        assert row['unit_of_measure']=='RFU' and row['statistic_id']=='00011' and row['parameter_code']=='32321'
        plan[number]=row,by[key]
    return plan
def request(number,series,year):
    first=f'{year}-01-01T00:00:00Z'
    last=f'{year}-12-31T23:59:59Z' if year<2026 else '2026-12-27T23:59:59Z'
    url=BASE+'continuous/items?time_series_id='+series['id']+'&datetime='+first+'/'+last+'&limit=50000&f=json'
    name='probe-year.json' if (number,year)==('07144790',2024) else 'fpc-'+number+'-'+str(year)+'.json.gz'
    return name,url
def tasks(plan):
    for year in DATES:
        for n,(r,loc) in plan.items():
            if not int(r['begin_utc'][:4])<=year<=int(r['end_utc'][:4]):continue
            yield n,year,*request(n,r,year)
def run():
    plan=catalogue(False)
    for n,year,name,url in tasks(plan):
        try:
            a=json.loads(x.get(name,url,4200000))
            assert not any(r['rel']=='next' for r in a['links'])
            print(n,year,len(a['features']),x.read(x.LEDGER)['received'],flush=True)
        except Exception as e:
            print('FAILED',n,year,str(e)[:140],flush=True)
            if 'HTTP 429' in str(e) or 'transfer_limit' in str(e):break
if __name__=='__main__':run()
