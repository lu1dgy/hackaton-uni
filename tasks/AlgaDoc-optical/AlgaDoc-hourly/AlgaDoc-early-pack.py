"""Extend the same USGS station time series backward in time, with no interpolation."""
import collections
import importlib
import json
import os
from pathlib import Path

early=importlib.import_module('AlgaDoc-early-fetch')
pack=importlib.import_module('AlgaDoc-pack')
root=Path(__file__).resolve().parent
out=root/'AlgaDoc-early.csv.gz'
audit=root/'AlgaDoc-early-audit.json'


def main():
    sites,loc=early.sources()
    ledger=early.x.read(early.x.LEDGER)['files']
    cutoff=pack.utc(pack.CUTOFF)
    sources={}
    checks={}
    path=out.with_suffix('.tmp')
    stream=pack.Stream(path)
    try:
        for series,metadata in sorted(early.targets().items()):
            meta=sites[series]
            station=metadata['station_id']
            site=loc[station]
            assert meta['monitoring_location_id']==station and site['properties']['site_type_code']=='LK'
            assert meta['unit_of_measure']=='RFU' and meta['statistic_id']=='00011' and meta['parameter_code']=='32321'
            assert (meta['sublocation_identifier'] or '')==metadata['sublocation']
            prev=None
            for year in early.years(meta):
                counts=collections.Counter()
                checks[series+'-'+str(year)]=counts
                for key,doc in early.page_stream(meta,year,True):
                    sources[key]={k:ledger[key][k] for k in ('sha256','url')}
                    for feature in doc['features']:
                        f=feature['properties']
                        assert feature['geometry']==site['geometry'] and f['time_series_id']==series and f['monitoring_location_id']==station
                        assert f['unit_of_measure']=='RFU' and f['statistic_id']=='00011' and f['parameter_code']=='32321'
                        stamp=pack.utc(f['time'])
                        assert stamp.year==year and (prev is None or prev<stamp)
                        prev=stamp
                        rejection=pack.reject(f,cutoff)
                        if rejection:
                            counts[rejection]+=1
                            continue
                        if stamp.second or stamp.minute or stamp.microsecond:
                            counts['off_hour']+=1
                            continue
                        modified=pack.utc(f['last_modified'])
                        assert stamp<=modified<=cutoff
                        stream.write([station,pack.z(stamp),f['value'],'RFU','32321',metadata['sensor_type'],metadata['depth_m'],
                                      metadata['depth_basis'],'Approved','','USGS',series,pack.z(modified)])
                        counts['accepted']+=1
    finally:
        stream.close()
    report=dict(sha256=early.x.digest(path.read_bytes()),cutoff=pack.CUTOFF,checks=checks,inputs=sources)
    os.replace(path,out)
    audit.write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')
    print('USGS 2018–22',sum(v['accepted'] for v in checks.values()),'hours',len(sources),'files')


if __name__=='__main__':
    main()
