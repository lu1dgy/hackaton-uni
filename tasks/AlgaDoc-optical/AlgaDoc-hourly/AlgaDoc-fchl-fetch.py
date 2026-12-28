"""Separate USGS relative chlorophyll channel (32315), and matching observed Willow Creek depths."""
import importlib,json,gzip
c=importlib.import_module('AlgaDoc-collect')
x=c.x
NUMBERS=['04236000','072632996','390029122410601','403859074555201','400853105563701']
def plan(offline=True):
    cat_url=c.URL.replace('32321','32315')
    items=json.loads(x.get('catalogue-32315.json',cat_url,3000000,offline))['features']
    ids=sorted({f['properties']['monitoring_location_id']for f in items if f['properties']['end_utc']and f['properties']['end_utc']>='2023'})
    loc=c.BASE+'monitoring-locations/items?id='+','.join(ids)+'&limit=500&f=json'
    sites=json.loads(x.get('relative-chl-sites.json',loc,500000,offline))
    locs={r['properties']['id']:r for r in sites['features']}
    candidates=[f['properties']for f in items if f['properties']['monitoring_location_id'][5:]in NUMBERS and f['properties']['end_utc'] and f['properties']['end_utc']>='2023']
    for p in sorted(candidates,key=lambda p:p['id']):
        site=p['monitoring_location_id']
        assert locs[site]['properties']['site_type_code']=='LK' and p['parameter_code']=='32315' and p['unit_of_measure']=='RFU'
        for year in sorted(c.DATES):
            if int(p['begin_utc'][:4])<=year<=int(p['end_utc'][:4]):
                name='fchl-'+p['id']+'-'+str(year)+'.json.gz'
                _,url=c.request(site[5:],p,year)
                yield p,locs[site],year,name,url
def depth(offline=True):
    url=c.BASE+'continuous/items?time_series_id=f488c57176f84eb986d835984a1f2847&datetime=2023-01-01T00:00:00Z/2024-12-31T23:59:59Z&limit=50000&f=json'
    for part in ('depth-willow.json.gz','depth-willow-2.json.gz'):
        assert url.startswith('https://api.waterdata.usgs.gov/ogcapi/')
        doc=json.loads(x.get(part,url,4300000,offline))
        yield part,doc
        url=next((k['href']for k in doc['links'] if k['rel']=='next'),None)
    assert not url
def pages(name,url,offline=True):
    seen=set()
    while url:
        assert url.startswith('https://api.waterdata.usgs.gov/ogcapi/') and url not in seen
        seen.add(url)
        page=name if len(seen)==1 else name[:-8]+'-page'+str(len(seen))+'.json.gz'
        doc=json.loads(x.get(page,url,4500000,offline))
        assert doc['numberReturned']==len(doc['features'])
        yield page,doc
        url=next((r['href']for r in doc['links']if r['rel']=='next'),None)
if __name__=='__main__':
    for p,loc,year,name,url in plan(False):
        try:
            for part,doc in pages(name,url,False):
                print(part,len(doc['features']),x.read(x.LEDGER)['received'],flush=True)
        except Exception as e:
            print('FAILED',name,str(e)[:150],flush=True)
            if 'HTTP 429' in str(e) or 'transfer_limit' in str(e):break
    else:list(depth(False))
