"""Extract real, approved USGS 32321 sensor observations only. Never interpolate, average or label episodes."""
import argparse,collections,csv,datetime as dt,gzip,hashlib,importlib,io,json,math,os,sys,tempfile
from pathlib import Path
sys.dont_write_bytecode=True
c=importlib.import_module('AlgaDoc-collect')
x=c.x
H=Path(__file__).resolve().parent
UTC=dt.timezone.utc
PRIMARY='AlgaDoc-hourly.csv.gz'
NATIVE='AlgaDoc-native.csv.gz'
RUNS='AlgaDoc-runs.csv'
STATIONS='AlgaDoc-sensors.csv'
REPORT='AlgaDoc-audit.json'
CHECKS='AlgaDoc-checksums.json'
FIELDS='station_id timestamp_utc value unit parameter_code sensor_type depth_m depth_basis approval_status qualifier source time_series_id last_modified_utc'.split()
CUTOFF='2026-12-28T00:00:00Z'
start_dt=dt.datetime.fromisoformat
SITES={
 '07144790':('Cheney Reservoir','','not_in_series_metadata','historical typical range 0.9144–1.8288 m below surface in 2014–21 report','https://pubs.usgs.gov/publication/sir20235037/full'),
 '391259097001800':('Milford Lake','','shallow','historical shallow monitor typically 0.5–1.0 m below surface in 2017–18 report','https://pubs.usgs.gov/sir/2020/5135/sir20205135.pdf'),
 '403859074555201':('Spruce Run Reservoir','6','nominal_below_surface','USGS sublocation, not measured per row',''),
 '421935121551200':('Upper Klamath Lake','','not_in_series_metadata','',''),
 '295826095082200':('Lake Houston','','not_in_series_metadata','',''),
 '294643095035200':('Lynchburg Reservoir','','not_in_series_metadata','',''),
 '04236000':('Skaneateles Lake','','not_in_series_metadata','',''),
 '142063398':('Bethany Lake','','not_in_series_metadata','',''),
 '400853105563701':('Willow Creek Reservoir','','not_in_series_metadata','','')}
def utc(a):
    v=start_dt(a)
    assert v.utcoffset() is not None
    return v.astimezone(UTC)
def z(t):return t.isoformat().replace('+00:00','Z')
def raw(name,info):
    p=x.ROOT/('AlgaDoc-'+name)
    data=gzip.decompress(p.read_bytes()) if p.suffix=='.gz' else p.read_bytes()
    assert x.digest(data)==info['sha256'],name
    return json.loads(data)
def write_csv(path,rows,columns):
    with path.open('w',encoding='utf-8',newline='')as f:
        w=csv.DictWriter(f,columns,lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
class Stream:
    def __init__(self,path):
        self.file=path.open('wb')
        self.csv=io.TextIOWrapper(gzip.GzipFile(fileobj=self.file,filename='',mode='wb',compresslevel=3,mtime=0),encoding='utf8',newline='')
        self.write=csv.writer(self.csv,lineterminator='\n').writerow
        self.write(FIELDS)
    def close(self):
        self.csv.close()
        self.file.close()
def reject(f,asof):
    if f['approval_status']!='Approved':return 'not_approved'
    if f['qualifier'] not in (None,[]):return 'qualifier'
    if f['value'] in ('',None):return 'blank'
    if not math.isfinite(float(f['value'])) or float(f['value'])<0:return 'invalid_or_negative'
    if utc(f['time'])>=utc(CUTOFF):return 'after_cutoff'
    if not f['last_modified'] or utc(f['last_modified'])>asof:return 'revision_unknown_or_future'
    return None
def temporal(timestamps):
    runs=[]
    for instant in timestamps:
        if runs and instant-runs[-1][1]==dt.timedelta(hours=1):
            runs[-1][1]=instant
        else:runs.append([instant,instant])
    return [(z(a),z(b),1+int((b-a).total_seconds()/3600))for a,b in runs]
def build(out,files,asof):
    catalogue=raw('catalogue-32321.json',files['catalogue-32321.json'])
    positions=raw('rfu-location.json',files['rfu-location.json'])
    sites={r['properties']['id']:r for r in positions['features']}
    primary=Stream(out/PRIMARY)
    native=Stream(out/NATIVE)
    summary=[]
    review={}
    years={}
    intervals=[]
    for n in sorted(c.SITES):
        station='USGS-'+n
        meta,=[r['properties']for r in catalogue['features']if r['properties']['monitoring_location_id']==station and r['properties']['end_utc'] and r['properties']['end_utc']>='2023']
        site=sites[station]
        props=site['properties']
        assert props['site_type_code']=='LK' and meta['parameter_code']=='32321' and meta['statistic_id']=='00011' and meta['unit_of_measure']=='RFU'
        water,depth,basis,detail,reference=SITES[n]
        if depth:assert meta['sublocation_identifier']==depth+' meters below water surface'
        prev=None
        hours=[]
        minutes=collections.Counter()
        active_years=collections.Counter()
        seen=set()
        rejected=collections.Counter()
        first=None
        for year in sorted(c.DATES):
            name,url=c.request(n,meta,year)
            if name not in files:continue
            assert files[name]['url']==url
            doc=raw(name,files[name])
            assert not any(s['rel']=='next'for s in doc['links']),name
            assert len(doc['features'])==doc['numberReturned']<50000
            audit=collections.Counter()
            qa=collections.Counter()
            valid=0
            top=0
            for item in doc['features']:
                f=item['properties']
                assert f['time_series_id']==meta['id'] and f['monitoring_location_id']==station
                assert f['statistic_id']=='00011' and f['parameter_code']=='32321' and f['unit_of_measure']=='RFU'
                assert item['geometry']==site['geometry']
                stamp=utc(f['time'])
                assert stamp.year==year and stamp not in seen
                seen.add(stamp)
                qa[str(f['approval_status'])+'|'+(','.join(f['qualifier']) if f['qualifier'] else 'none')]+=1
                reason=reject(f,asof)
                if reason:
                    audit[reason]+=1
                    rejected[reason]+=1
                    continue
                modified=utc(f['last_modified'])
                assert modified>=stamp,(stamp,modified)
                if prev is not None:
                    assert stamp>prev
                    minutes[(stamp-prev).total_seconds()/60]+=1
                if first is None:first=stamp
                prev=stamp
                row=[station,z(stamp),f['value'],'RFU','32321','in_situ_phycocyanin_fluorometer',depth,basis,'Approved','','USGS',meta['id'],z(modified)]
                native.write(row)
                valid+=1
                if not (stamp.minute or stamp.second or stamp.microsecond):
                    primary.write(row)
                    hours.append(stamp)
                    top+=1
                    active_years[year]+=1
            years[name]=dict(station_id=station,year=year,received=len(doc['features']),approved_native=valid,exact_hours=top,rejected=dict(audit),source_qa=dict(qa))
            del doc
        if not seen:continue
        runs=temporal(hours)
        assert sum(k for a,b,k in runs)==len(hours)
        gates={f'continuous_24h_history_plus_{h}h':sum(max(k-23-h,0)for a,b,k in runs)for h in (24,48,72)}
        for a,b,k in runs:intervals.append(dict(station_id=station,start_utc=a,end_utc=b,consecutive_hours=k))
        xc,yc=site['geometry']['coordinates']
        native_count=len(seen)-sum(rejected.values())
        rec=dict(station_id=station,waterbody=water,site_name=props['monitoring_location_name'],
                 state=props['state_name'],lon=xc,lat=yc,parameter_code='32321',unit='RFU',
                 sensor_type='in_situ_phycocyanin_fluorometer',model_from_metadata=meta.get('web_description'),
                 time_series_id=meta['id'],sublocation=meta.get('sublocation_identifier'),depth_m=depth,
                 depth_basis=basis,depth_note=detail,depth_reference=reference,
                 source='https://waterdata.usgs.gov/monitoring-location/'+station+'/',
                 first_native_utc=z(first) if first else '',last_native_utc=z(prev) if prev else '',
                 raw_rows=len(seen),approved_native=native_count,exact_hours=len(hours),
                 years_with_hours=len(active_years),mode_step_min=minutes.most_common(1)[0][0]if minutes else '',
                 longest_run_hours=max((k for a,b,k in runs),default=0),**gates)
        summary.append(rec)
        review[station]=dict(years=dict(active_years),rejected=dict(rejected),**gates)
    primary.close()
    native.close()
    assert summary and intervals
    write_csv(out/STATIONS,summary,list(summary[0]))
    write_csv(out/RUNS,intervals,list(intervals[0]))
    totals={key:sum(r[key]for r in summary)for key in ('raw_rows','approved_native','exact_hours',*gates)}
    totals.update(sites=sum(bool(r['exact_hours'])for r in summary),distinct_years_2plus=sum(r['years_with_hours']>=2 for r in summary))
    audit=dict(schema='AlgaDoc-USGS-fPC/1',snapshot_utc=z(asof),cutoff_exclusive=CUTOFF,
       site_type='LK',statistic_id='00011',parameter='32321',unit='RFU',native=NATIVE,exact_hours=PRIMARY,
       scope='point_sensor_observations_only',release='retrospective_only',
       qa='Approved, no qualifiers, finite nonnegative, known revision no later than snapshot',
       time_grid='UTC exact hh:00:00Z, raw observation, no interpolation or averaging',
       continuous_anchors='24 observations ending at issue, and all H following exact hours, no event/label inference',
       license_url='https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits',
       totals=totals,stations=review,by_file=years,inputs=files)
    x.save(out/REPORT,audit)
    checks={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in out.glob('AlgaDoc-*')if p.name!=CHECKS}
    x.save(out/CHECKS,checks)
    return totals
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--dest',default='AlgaDoc-release')
    parser.add_argument('--verify',action='store_true')
    opts=parser.parse_args()
    assert Path(opts.dest).name==opts.dest and opts.dest.startswith('AlgaDoc-')
    dest=H/opts.dest
    if opts.verify:
        manifest=x.read(dest/REPORT)
        files=manifest['inputs'];stamp=utc(manifest['snapshot_utc'])
    else:
        assert not dest.exists(),'use a fresh directory'
        names=x.read(x.LEDGER)['files']
        files={name:m for name,m in names.items() if (name in ('probe-year.json','catalogue-32321.json','rfu-location.json') or name.startswith('fpc-'))and (x.ROOT/('AlgaDoc-'+name)).exists()}
        stamp=dt.datetime.now(UTC)
    with tempfile.TemporaryDirectory(dir=x.ROOT,prefix='AlgaDoc-export-')as tmp:
        out=Path(tmp)/opts.dest
        out.mkdir()
        totals=build(out,files,stamp)
        if opts.verify:
            assert (dest/CHECKS).read_bytes()==(out/CHECKS).read_bytes()
            assert all(x.digest((dest/k).read_bytes())==v for k,v in x.read(dest/CHECKS).items())
        else:out.replace(dest)
        print('verified' if opts.verify else 'built',dest,totals,flush=True)
if __name__=='__main__':main()
