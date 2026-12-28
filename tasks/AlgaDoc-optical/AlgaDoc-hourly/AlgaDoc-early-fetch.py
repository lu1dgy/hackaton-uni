"""Only USGS relative phycocyanin, 2018–22. Pin by (location, time series), never substitute depths."""
import csv,importlib,json,sys
from pathlib import Path
sys.dont_write_bytecode=True
HOME=Path(__file__).resolve().parent
c=importlib.import_module('AlgaDoc-collect')
x=c.x
YEARS=range(2018,2023)
def targets():
    with (HOME/'AlgaDoc-release/AlgaDoc-sensors.csv').open()as f:
        return {r['time_series_id']:r for r in csv.DictReader(f)if int(r['exact_hours'])}
def sources(offline=True):
    features=json.loads(x.get('catalogue-32321.json',c.URL,2300000,offline))['features']
    catalog={r['properties']['id']:r['properties'] for r in features}
    stations=sorted({p['monitoring_location_id']for p in catalog.values() if p['begin_utc']and p['begin_utc']<'2023'and p['end_utc']>='2018'}|{r['station_id']for r in targets().values()})
    url=c.BASE+'monitoring-locations/items?id='+','.join(stations)+'&limit=500&f=json'
    sites=json.loads(x.get('fpc-early-locations.json',url,900000,offline))['features']
    loc={r['properties']['id']:r for r in sites}
    assert sorted(loc)==stations
    return catalog,loc
def request(p,y):
    assert y in YEARS
    _,url=c.request(p['monitoring_location_id'][5:],p,y)
    return 'early-'+p['id']+'-'+str(y)+'.json.gz',url
def page_stream(p,y,offline):
    name,url=request(p,y)
    part=0; visited=set()
    while url:
        assert url.startswith('https://api.waterdata.usgs.gov/ogcapi/') and url not in visited
        visited.add(url)
        key=name if not part else name[:-8]+'-page'+str(part+1)+'.json.gz'
        doc=json.loads(x.get(key,url,4200000,offline))
        assert len(doc['features'])==doc['numberReturned']
        yield key,doc
        url=next((r['href']for r in doc['links']if r['rel']=='next'),None)
        part+=1
def years(p):
    return [y for y in YEARS if p['begin_utc'] and int(p['begin_utc'][:4])<=y<=int(p['end_utc'][:4])]
def collect(ids=None):
    catalog,loc=sources(False)
    selected=ids or list(targets())
    for p in catalog.values():
        if years(p) and loc[p['monitoring_location_id']]['properties']['site_type_code']=='LK':
            print(p['id'],loc[p['monitoring_location_id']]['properties']['monitoring_location_name'],
                  years(p),p['sublocation_identifier'],p.get('web_description'),flush=True)
    for y in reversed(YEARS):
        for i in selected:
            p=catalog[i]
            assert loc[p['monitoring_location_id']]['properties']['site_type_code']=='LK'
            if y not in years(p):continue
            try:
                for key,doc in page_stream(p,y,False):
                    print('OK',key,len(doc['features']),x.read(x.LEDGER)['received'],flush=True)
            except Exception as e:
                print('FAILED',i,y,str(e)[:170],flush=True)
                if '429' in str(e) or 'transfer_limit' in str(e):raise
if __name__=='__main__':collect(sys.argv[1:] or None)
