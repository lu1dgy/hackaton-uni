"""Build exact-hour inputs for a preregistered AlgaDoc timing replay. Local USGS cache only."""
from collections import Counter
import csv, gzip, importlib, io, json
from pathlib import Path
import datetime as dt

f=importlib.import_module('AlgaDoc-fchl-fetch')
pack=importlib.import_module('AlgaDoc-pack')
ROOT=Path(__file__).resolve().parent
CUTOFF=pack.utc('2026-12-28T00:00:00Z')
NAMES={'04236000':'Skaneateles Lake','072632996':'Lake Maumelle · raw water intake',
       '390029122410601':'Clear Lake','403859074555201':'Spruce Run Reservoir',
       '400853105563701':'Willow Creek Reservoir'}
ZONES={'EST':'America/New_York','CST':'America/Chicago','PST':'America/Los_Angeles','MST':'America/Denver'}


def run():
    inputs={}
    sites={}
    known=set()
    archive=io.StringIO(newline='')
    out=csv.writer(archive,lineterminator='\n')
    out.writerow(['series','utc','rfu','modified_utc'])
    meta=f.x.read(f.x.LEDGER)['files']
    for p,loc,year,name,url in f.plan():
        sid=p['id']
        station=p['monitoring_location_id']
        assert station==loc['properties']['id'] and loc['properties']['site_type_code']=='LK'
        node=dict(name=NAMES[station[5:]],station=station,placement=p['sublocation_identifier'],
                  timezone=ZONES[loc['properties']['time_zone_abbreviation']],
                  url='https://waterdata.usgs.gov/monitoring-location/'+station+'/')
        assert sites.setdefault(sid,node)==node
        for key,doc in f.pages(name,url,True):
            qa=Counter()
            info=meta[key]
            inputs[key]=dict(sha256=info['sha256'],url=info['url'],screen=qa)
            assert info['url'].startswith('https://api.waterdata.usgs.gov/') and (key!=name or info['url']==url)
            for row in doc['features']:
                v=row['properties']
                assert v['time_series_id']==sid and v['monitoring_location_id']==station and row['geometry']==loc['geometry']
                assert v['statistic_id']=='00011' and v['parameter_code']=='32315' and v['unit_of_measure']=='RFU'
                moment=pack.utc(v['time'])
                assert moment.year==year and (sid,moment) not in known
                known.add((sid,moment))
                skip=pack.reject(v,CUTOFF)
                if skip:
                    qa[skip]+=1
                    continue
                if moment.second or moment.minute or moment.microsecond:
                    qa['off_hour']+=1
                    continue
                mod=pack.utc(v['last_modified'])
                assert moment<=mod<=CUTOFF
                qa['kept']+=1
                out.writerow([sid,pack.z(moment),v['value'],pack.z(mod)])
    raw=gzip.compress(archive.getvalue().encode(),mtime=0)
    (ROOT/'AlgaDoc-intake.csv.gz').write_bytes(raw)
    info=dict(parameter='32315',unit='RFU',cutoff=pack.z(CUTOFF),series=sites,sources=inputs,
              sha256=f.x.digest(raw),valid=sum(p['screen']['kept'] for p in inputs.values()))
    (ROOT/'AlgaDoc-intake.json').write_text(json.dumps(info,indent=1,sort_keys=True)+'\n')
    print('Approved hourly samples',info['valid'],'channels',len(sites))


if __name__=='__main__':run()
