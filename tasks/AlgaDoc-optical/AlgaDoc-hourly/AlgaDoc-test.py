"""Independent byte/record/window checks on the published USGS fPC data. No HTTP."""
import collections,csv,datetime as dt,gzip,hashlib,io,itertools,json,math,os,sys
from pathlib import Path
BASE=Path(__file__).resolve().parent
ROOT=Path.home()/'.cache/algadoc/parallel/AlgaDoc-optical/AlgaDoc-hourly'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def parse(t):return dt.datetime.fromisoformat(t).astimezone(dt.timezone.utc)
def rows(path):
    with (gzip.open(path,'rt') if path.suffix=='.gz'else path.open())as f:
        yield from csv.DictReader(f)
def verify(folder):
    expected=json.loads((folder/'AlgaDoc-checksums.json').read_bytes())
    assert all(sha(folder/k)==v for k,v in expected.items())
    info=json.loads((folder/'AlgaDoc-audit.json').read_bytes())
    stamp=parse(info['snapshot_utc'])
    native=rows(folder/'AlgaDoc-native.csv.gz')
    exact=rows(folder/'AlgaDoc-hourly.csv.gz')
    series={r['station_id']:r for r in rows(folder/'AlgaDoc-sensors.csv')}
    source={k:v for k,v in info['inputs'].items() if k in info['by_file']}
    yy=collections.Counter();bad=collections.Counter();count=0;valid=0;hours=0
    supports=collections.defaultdict(list)
    for file in sorted(source,key=lambda p:(info['by_file'][p]['station_id'],info['by_file'][p]['year'])):
        path=ROOT/('AlgaDoc-'+file)
        b=path.read_bytes()
        if path.suffix=='.gz':b=gzip.decompress(b)
        assert hashlib.sha256(b).hexdigest()==source[file]['sha256']
        archive=json.loads(b)
        assert not any(k.get('rel')=='next'for k in archive['links'])
        station=info['by_file'][file]['station_id']
        prev=None
        for item in archive['features']:
            raw=item['properties']
            count+=1
            assert raw['monitoring_location_id']==station and series[station]['time_series_id']==raw['time_series_id']
            assert raw['unit_of_measure']=='RFU' and raw['parameter_code']=='32321' and raw['statistic_id']=='00011'
            t=parse(raw['time'])
            assert prev is None or t>prev
            prev=t
            if raw['approval_status']!='Approved':bad['status']+=1;continue
            if raw['qualifier']:bad['qualified']+=1;continue
            if raw['value'] in (None,'') or not math.isfinite(float(raw['value']))or float(raw['value'])<0:bad['value']+=1;continue
            if not raw['last_modified'] or parse(raw['last_modified'])>stamp:bad['revision']+=1;continue
            assert t<parse(info['cutoff_exclusive']) and t<=parse(raw['last_modified'])
            row=next(native)
            valid+=1
            assert row['station_id']==station and row['time_series_id']==raw['time_series_id'] and row['timestamp_utc'].endswith('Z')
            assert parse(row['timestamp_utc'])==t and parse(row['last_modified_utc'])==parse(raw['last_modified'])
            assert row['value']==raw['value'] and row['unit']==raw['unit_of_measure']
            assert row['approval_status']==raw['approval_status'] and not row['qualifier']
            assert row['depth_m']==series[station]['depth_m']
            if t.timestamp()%3600==0:
                assert next(exact)==row
                supports[station].append(int(t.timestamp()//3600))
                hours+=1
                yy[t.year]+=1
    assert next(native,None) is None and next(exact,None) is None
    totals=info['totals']
    assert (count,valid,hours)==tuple(totals[k] for k in ('raw_rows','approved_native','exact_hours'))
    allruns=list(rows(folder/'AlgaDoc-runs.csv'))
    windows=collections.Counter()
    stations={}
    for key,ts in supports.items():
        assert ts==sorted(set(ts))
        runs=[r for r in allruns if r['station_id']==key]
        assert ts==list(itertools.chain.from_iterable(
            range(int(parse(r['start_utc']).timestamp()//3600),int(parse(r['end_utc']).timestamp()//3600)+1)for r in runs))
        indexes={}
        for h in (24,48,72):
            # Directly check both ends at an index offset, independent of run-length formula.
            hits=sum(ts[j+h]-ts[j-23]==h+23 for j in range(23,len(ts)-h))
            assert hits==int(series[key]['continuous_24h_history_plus_'+str(h)+'h'])
            indexes[h]=hits
            windows[h]+=hits
        stations[key]=dict(hours=len(ts),windows=indexes)
    assert all(totals['continuous_24h_history_plus_'+str(h)+'h']==n for h,n in windows.items())
    assert len(stations)==totals['sites']
    result=dict(manifest_sha256=sha(folder/'AlgaDoc-checksums.json'),files=len(source),raw=count,
            rejected=bad,native=valid,hours=hours,exact_utc_years=yy,windows=windows,stations=stations)
    print({k:v for k,v in result.items() if k!='stations'})
    return result
if __name__=='__main__':
    obj=verify(BASE/'AlgaDoc-release')
    early=rows(BASE/'AlgaDoc-pilot'/'AlgaDoc-hourly.csv.gz')
    # The earlier snapshot covers 2023/24 only.
    for row in rows(BASE/'AlgaDoc-release'/'AlgaDoc-hourly.csv.gz'):
        if row['timestamp_utc']<'2025':assert next(early)==row
    assert next(early,None)is None
    obj['pilot_exact_subset']=True
    tmp=ROOT/'AlgaDoc-verified.json'
    tmp.write_text(json.dumps(obj,indent=2))
    tmp.replace(BASE/tmp.name)
