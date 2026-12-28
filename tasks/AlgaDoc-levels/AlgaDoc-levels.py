"""Build and validate a standalone AlgaDoc water level release, without network access."""
from collections import Counter, defaultdict
from datetime import date, datetime, timezone, timedelta
import argparse
import csv
import gzip
import json
import math
from pathlib import Path
import re
import runpy
import shapely

HERE = Path(__file__).resolve().parent
F = runpy.run_path(str(HERE/'AlgaDoc-fetch.py'))
CACHE, ROOT, SITE, sha = (F[k] for k in ('CACHE','ROOT','SITE','sha'))
SHORE,LOCAL_SHORE,SOURCE = (F[k] for k in ('SHORE','LOCAL_SHORE','HYDRO'))
MIN_SHORE_M = 500
MAX_ERROR_M = .5
START = '2023-01-01'
PRODUCTS = {'10d': (('TPJOJS.2.5','TPJOJS.2.6.1'),'SEN6A',10), '27a': (('S3A.3.1',),'S3A',27),
            '27b': (('S3B.3.1',),'S3B',27)}
COLUMNS = ['date','source_hhmm','cycle','egm2008_m','relative_m','relative_error_m','provisional']
DATAFILE = HERE/'AlgaDoc-levels.json.gz'
SUMMARY = HERE/'AlgaDoc-levels-audit.json'
SOURCES = HERE/'AlgaDoc-levels-sources.json'
SERIES = HERE/'AlgaDoc-levels-series.csv'
REFERENCE = 'https://earth.gsfc.nasa.gov/gwm/lake/Index'
CREDIT = ('Lake/Reservoir surface elevation products are courtesy of NASA and the USDA/FAS '
          'and provided via the Water Measurements web portal '+REFERENCE)


def pack(obj):
    return json.dumps(obj,ensure_ascii=False,allow_nan=False,sort_keys=True,separators=(',',':')).encode()


def check(condition, label):
    if not condition:
        raise ValueError(label)


def geometry_index(positions, catalog_ids, geo_selection=None):
    """Check all available HydroLAKES rings near a target, not just the candidate names."""
    from shapely.geometry import Point, box
    points = [Point(x,y) for x,y in positions]
    tree = shapely.STRtree(points)
    matches = defaultdict(list)
    n, invalid_inputs, files = 0, 0, {}
    ids=set()
    for p in sorted(SHORE.glob('*.json.gz'))+sorted(LOCAL_SHORE.glob('*.json.gz')):
        if geo_selection is not None and p.name not in geo_selection:
            continue
        blob = p.read_bytes()
        data = json.loads(gzip.decompress(blob))
        if data.get('spatialReference',{}).get('wkid')!=4326 or data.get('exceededTransferLimit'):
            invalid_inputs += 1
            continue
        files[p.name] = sha(blob)
        for feature in data['features']:
            ident = str(feature['attributes']['Hylak_id'])
            if p.parent==LOCAL_SHORE and ident in ids:
                continue
            ids.add(ident)
            rings = feature['geometry']['rings']
            n += 1
            candidate = set()
            for ring in rings:
                if len(ring)<4:continue
                x,y = zip(*ring)
                candidate.update(tree.query(box(min(x),min(y),max(x),max(y))))
            if not candidate:
                continue
            # Suspicious boundaries are quarantined, not silently repaired.
            polys = [shapely.Polygon(r) for r in rings if len(r)>=4]
            valid = (len(polys)==len(rings) and all(r[0]==r[-1] for r in rings)
                     and all(g.is_valid and g.bounds[2]-g.bounds[0]<180 for g in polys))
            digest = sha(pack(rings))
            for j in candidate:
                point = points[j]
                if not valid:
                    if any(g.intersects(point) for g in polys):
                        matches[j].append((ident,0,p.name,digest,'invalid_geometry'))
                    continue
                inside = sum(g.contains(point) for g in polys)%2
                if not inside and not any(g.touches(point) for g in polys):
                    continue
                # Conservative angular lower bound for the 500 m exclusion zone.
                scale = 110000*math.cos(math.radians(abs(point.y)+.02))
                lower = min(g.boundary.distance(point) for g in polys)*scale
                matches[j].append((ident,int(math.floor(lower)),p.name,digest,
                                   'inside' if lower>=MIN_SHORE_M else 'near_shore'))
    check(n>0,'No WGS84 HydroLAKES geometry inputs found')
    return matches,dict(files=files,features=n,unique_ids=len(ids),catalogue_ids=len(catalog_ids),
                        catalogue_geometry_ids=len(catalog_ids & ids),invalid_files=invalid_inputs)


def header(row, raw):
    lines = raw.decode('latin1').splitlines()
    check(len(lines)>45 and b': Data Processing Version ID' in raw[:124],'format')
    versions,mission,period = PRODUCTS[row['resolution']]
    v=lines[0].split()[0]
    check(v in versions,'unreviewed_version')
    target,name = lines[1].split(':',1)[0].strip().split(maxsplit=1)
    trim = lambda s: F['normalize'](re.sub(r'\s+\d+\s*$','',s))
    check(target==row['target'] and trim(name)==F['normalize'](row['name']),'source_identity')
    lat,lon = map(float,lines[2].split(':')[0].split())
    if 180<lon<=360:lon-=360
    check(-180<=lon<=180 and -85<lat<85,'coordinate')
    pass_no = int(lines[4].split()[0])
    ref_cycle = int(lines[5].split()[0])
    flags = [s for s in lines if s.startswith('Column ')]
    check(len(flags)==16 and 'EGM2008' in flags[14] and 'frozen surface' in flags[13]
          and 'Estimated error' in flags[6] and '999.99' in flags[5]
          and ('IGDR=1' if period==10 else 'STC=1') in flags[15], 'column_semantics')
    shifts = [float(s.split('=')[1].split()[0]) for s in lines if re.match(r'^c\s+EGM2008\s+=',s)]
    check(len(shifts)==1 and math.isfinite(shifts[0]),'no_egm2008_offset')
    meta = dict(version=v,mission=mission,period_days=period,lat=lat,lon=lon,pass_no=pass_no,
                reference_cycle=ref_cycle,offset_egm2008_m=shifts[0],
                source_flag=['GDR','IGDR'] if period==10 else ['NTC','STC'],
                reference_mission=lines[5].split('derived from')[-1].split('cycle')[0].strip())
    return meta, lines[lines.index(flags[-1])+1:]


def screen(lines, row, meta, issue):
    discarded = Counter()
    accepted = []
    for line in lines:
        fields = line.split()
        if not fields:continue
        if len(fields)<3 or not re.fullmatch(r'\d{8}',fields[2]):
            discarded['malformed_date']+=1
            continue
        if fields[2]=='99999999':
            discarded['undated_placeholders_all_years']+=1
            continue
        if fields[2]<'20230101':
            continue
        if len(fields)!=16 or fields[0]!=meta['mission']:
            discarded['other_mission_or_layout']+=1
            continue
        try:
            stamp = datetime.strptime(fields[2]+' '+fields[3]+' '+fields[4],'%Y%m%d %H %M')
            cycle = int(fields[1])
            rel,err,value = (float(fields[k]) for k in (5,6,14))
        except ValueError:
            discarded['invalid_fields']+=1
            continue
        if stamp.date()>=issue:
            discarded['incomplete_day']+=1
            continue
        if not all(map(math.isfinite,(rel,err,value))) or rel==999.99 or value==9999.99:
            discarded['missing_height']+=1
            continue
        if fields[13]!='0':
            discarded['ice_flag']+=1
            continue
        if row['freeze']:
            start, end = row['ice_start'], row['ice_end']
            if not start or not end or (stamp.month-start)%12 <= (end-start)%12:
                discarded['freeze_window']+=1
                continue
        if err==99.999 or err<0 or err>MAX_ERROR_M:
            discarded['unknown_or_high_error']+=1
            continue
        if (fields[15] not in ('0','1') or fields[8] not in ('AMR','ECM','RAD')
                or fields[9:11]!=['GIM','ECM'] or fields[11] not in ('0','1')
                or fields[12]!=('2' if meta['mission']=='SEN6A' else '1')):
            discarded['unresolved_corrections_or_mode']+=1
            continue
        if abs(value-rel-meta['offset_egm2008_m'])>.020001:
            discarded['datum_mismatch']+=1
            continue
        accepted.append([stamp.date().isoformat(),stamp.strftime('%H:%M'),cycle,value,rel,err,int(fields[15])])
    dates = Counter(a[0]for a in accepted)
    cycles = Counter(a[2]for a in accepted)
    rows = sorted(a for a in accepted if dates[a[0]]==cycles[a[2]]==1)
    discarded['ambiguous_day_or_cycle']+=len(accepted)-len(rows)
    check(all(a[2]<b[2] for a,b in zip(rows,rows[1:])),'cycle_order')
    return rows,dict(discarded)


def changes(rows, period):
    out=[]
    for a,b in zip(rows,rows[1:]):
        days=(date.fromisoformat(b[0])-date.fromisoformat(a[0])).days
        if b[2]-a[2]!=1 or abs(days-period)>1:
            continue
        out.append([a[0],b[0],days,round(b[3]-a[3],2)])
    return out


def build(issue, selected=None, geo_selection=None):
    current = F['catalogue']()
    candidates = F['candidates']()
    if selected is not None:
        candidates=[r for r in candidates if r['file'] in selected]
        check({r['file'] for r in candidates}==set(selected),'Reference product removed or renamed')
    descriptors = {}
    found = []
    for r in candidates:
        p=CACHE/('AlgaDoc-'+r['file'])
        if not p.exists():continue
        raw=p.read_bytes()
        item=dict(sha256=sha(raw),url=SITE+'timeseries/'+r['file'],table=r['table'],
                  cache_mtime_utc=datetime.fromtimestamp(p.stat().st_mtime,timezone.utc).isoformat(timespec='seconds'),
                  name=r['name'],name_candidates=r['candidates'])
        descriptors[r['file']] = item
        try:
            meta,lines=header(r,raw)
            found.append((r,meta,lines,item))
        except ValueError as error:
            item['decision']='header_'+str(error)
    check(found,'No supported time series in local cache')
    matches,geometry=geometry_index([(meta['lon'],meta['lat']) for r,meta,lines,item in found],
                                    set(current),geo_selection)
    lakes=defaultdict(list)
    for j,(r,meta,lines,item) in enumerate(found):
        hits=matches[j]
        item['polygon_matches']=[dict(hydrolakes=x[0],shore_screen_m=x[1],status=x[4]) for x in hits]
        if len(hits)!=1:
            item['decision']='ambiguous_geometry' if hits else 'no_matching_polygon'
            continue
        i, distance, filename, digest, status=hits[0]
        if status!='inside' or i not in r['candidates']:
            item['decision']=status if status!='inside' else 'unconfirmed_name'
            continue
        rows,excluded=screen(lines,r,meta,issue)
        item.update(hydrolakes=i,geometry_file=filename,geometry_sha256=digest,
                    shore_screen_m=distance,rejected_rows=excluded,retained_rows=len(rows))
        pairs=changes(rows,meta['period_days'])
        if len(rows)<2 or not pairs:
            item['decision']='no_consecutive_valid_cycles'
            continue
        item['decision']='accepted'
        series=dict(**meta,target=r['target'],name=r['name'],region=r['region'],source_country=r['country'],
                    url=item['url'],sha256=item['sha256'],advisories=r['advisories'],freeze=r['freeze'],
                    ice_months=[r['ice_start'],r['ice_end']],shore_screen_m=distance,
                    rows=rows,latest_change=pairs[-1] if pairs[-1][1]==rows[-1][0] else None,
                    latest_change_provisional=bool(rows[-1][6] or rows[-2][6])
                        if pairs[-1][1]==rows[-1][0] else None)
        lakes[i].append(series)
    check(lakes,'No validated series')
    sources=dict(products=descriptors,geometry=geometry,tables={
        k:dict(sha256=sha((CACHE/('AlgaDoc-'+k)).read_bytes()),url=SITE+'html/'+k)for k in F['TABLES']})
    index={i:dict(name=current[i]['name'],country=current[i]['country'],series=sorted(v,key=lambda x:x['url']))
           for i,v in lakes.items()}
    product=dict(schema='AlgaDoc-levels/1',issued=str(issue),cutoff_exclusive=str(issue),first_allowed=START,
        metric=9,source='NASA GWM and USDA/FAS',portal=REFERENCE,credit=CREDIT,
        license='Public domain according to NASA GWM',license_url=SITE,geometry_source=SOURCE,
        datum='EGM2008',unit='m',columns=COLUMNS,change_columns=['from_date','to_date','elapsed_days','delta_m'],
        scope='Satellite track by lake. No merger of targets, missions, versions, passes, gauges or datums.',
        availability='Observation dates only. Exact publication times unknown. Do not backdate forecast inputs.',
        quality='Flag 1 denotes IGDR or STC. Ice flag 0 may mean unknown. Shore screen is approximate.',
        lakes=index)
    return product,sources


def summary(product,sources,blob):
    issue=date.fromisoformat(product['issued'])
    cutoff=str(issue-timedelta(days=30))
    lakes=product['lakes']
    items=[(i,t)for i,r in lakes.items()for t in r['series']]
    days={(i,row[0])for i,t in items for row in t['rows']}
    latest={i:max(t['rows'][-1][0]for t in v['series'])for i,v in lakes.items()}
    changes_now={i for i,t in items if t['latest_change'] and t['latest_change'][1]==latest[i] and latest[i]>=cutoff}
    latest_final={i for i,t in items if t['rows'][-1][0]==latest[i] and latest[i]>=cutoff and not t['rows'][-1][6]}
    countries=Counter(r['country']for r in lakes.values())
    geo={region:len({i for i,t in items if t['region']==region})for region in sorted({t['region']for _,t in items})}
    recent={i for i,d in days if d>=cutoff}
    counts=Counter()
    for descriptor in sources['products'].values():counts.update(descriptor.get('rejected_rows',{}))
    return dict(issued=str(issue),sha256=sha(blob),
        catalogue_ids=sources['geometry']['catalogue_ids'],
        catalogue_geometry_ids=sources['geometry']['catalogue_geometry_ids'],
        inspected_products=len(sources['products']),recent_start=cutoff,
        date_range=[min(d for _,d in days),max(d for _,d in days)],
        products=len(items),lakes=len(lakes),lake_days=len(days),records=sum(len(t['rows'])for _,t in items),
        provisional=sum(row[6]for _,t in items for row in t['rows']),
        consecutive_pairs=sum(len(changes(t['rows'],t['period_days']))for _,t in items),
        recent_lakes=len(recent),recent_change_lakes=len(changes_now),
        recent_latest_nonprovisional_lakes=len(latest_final),
        recent_only_provisional_latest_lakes=len(recent-latest_final),
        recent_change_nonprovisional_lakes=len({i for i,t in items if i in changes_now
            and t['latest_change'] and t['latest_change'][1]==latest[i] and not t['latest_change_provisional']}),
        absolute_change_over_5m_review=sum(abs(x[3])>5 for _,t in items for x in changes(t['rows'],t['period_days'])),
        recent_without_provisional=len({i for i,t in items for r in t['rows'] if r[0]>=cutoff and not r[6]}),
        by_year={str(y):dict(lakes=len({i for i,d in days if d.startswith(str(y))}),
                                  lake_days=sum(d.startswith(str(y))for _,d in days))for y in range(2023,issue.year+1)},
        by_catalogue_country=countries,by_source_region=geo,
        decisions=Counter(r['decision']for r in sources['products'].values()),rejected_rows=counts,
        combined_countries=len(countries),max_relative_error_m=MAX_ERROR_M,min_shore_screen_m=MIN_SHORE_M,
        source=REFERENCE,license_url=SITE,credit=CREDIT)


def write(product,sources):
    payload=gzip.compress(pack(product),mtime=0)
    info=summary(product,sources,payload)
    for path,blob in [(DATAFILE,payload),(SOURCES,pack(sources)),
                      (SUMMARY,json.dumps(info,ensure_ascii=False,sort_keys=True,indent=2).encode())]:
        tmp=path.with_suffix('.part')
        tmp.write_bytes(blob)
        tmp.replace(path)
    with SERIES.open('w',encoding='utf-8-sig',newline='')as out:
        writer=csv.writer(out)
        writer.writerow(['hydrolakes','catalogue_name','catalogue_country','source_region','target','mission',
                         'version','pass','dates','start','end','height_EGM2008_m','relative_error_m',
                         'provisional','delta_from','elapsed_days','delta_m','delta_provisional','source_url'])
        for i,r in sorted(product['lakes'].items(), key=lambda t:int(t[0])):
            for t in r['series']:
                first, last=t['rows'][0],t['rows'][-1]
                delta=t['latest_change'] or ['','','','']
                writer.writerow([i,r['name'],r['country'],t['region'],t['target'],t['mission'],t['version'],
                                 t['pass_no'],len(t['rows']),first[0],last[0],last[3],last[5],last[6],
                                 delta[0],delta[2],delta[3],t['latest_change_provisional'],t['url']])
    print(json.dumps(info,ensure_ascii=False,indent=1))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify',action='store_true')
    args=parser.parse_args()
    if args.verify:
        expected=json.loads(gzip.decompress(DATAFILE.read_bytes()))
        manifest=json.loads(SOURCES.read_bytes())
        product,provenance=build(date.fromisoformat(expected['issued']),manifest['products'],
                                 manifest['geometry']['files'])
        check(product==expected,'Output differs from source reconstruction')
        def stable(details):
            return {k:{f:v for f,v in d.items() if f!='cache_mtime_utc'} for k,d in details.items()}
        check(stable(provenance['products'])==stable(manifest['products']) and provenance['tables']==manifest['tables'],
              'Source manifest differs')
        for k,v in manifest['geometry']['files'].items():
            check(provenance['geometry']['files'].get(k)==v,'Geometry changed '+k)
        check(summary(product,manifest,DATAFILE.read_bytes())==json.loads(SUMMARY.read_bytes()),'Audit counts differ')
        print('Verified NASA files, WGS84 polygons and all retained level rows.')
    else:
        write(*build(datetime.now(timezone.utc).date()))
