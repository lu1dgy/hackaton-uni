"""Summaries of dated taxon records and verified water-source relationships for AlgaDoc.

Neither a taxon occurrence nor the link from a plant to its source lake is a
water-quality measurement. Keep both separate from every prediction matrix.
"""
import datetime as dt
import gzip,hashlib,json
from collections import Counter
from .field import save
from .forecast import DATA,utc

TASKS=DATA.parents[2]/'tasks'

def source_link():
    root=TASKS/'AlgaDoc-filters'
    link=json.loads((root/'AlgaDoc-origin/AlgaDoc-origin.json').read_bytes())
    audit=json.loads((root/'AlgaDoc-filters-audit.json').read_bytes())
    code=link['system_id']
    k=link['source_hydrolakes_id']
    geom=link['geometry']
    if not (code=='00304' and k=='110704' and link['relation']=='source_waterbody_only'
            and not link['outlet_observations_are_ambient'] and link['matched_raw_filter_pairs']==0
            and not link['ambient_observations_added'] and link['filter_import_sha256']==audit['sha256']
            and geom['point_hits']==1 and geom['candidate_overlaps'][k]['contains_lake_reference']
            and geom['official_name']==link['source_name']=='Woahink Lake'
            and link['filter_rows']==audit['systems'][code]['distinct_days']):
        raise ValueError('Water-source relationship needs re-verification')
    fields=('relation','source_hydrolakes_id','source_name','system_id','inventory','geometry_attribution',
            'matched_raw_filter_pairs','outlet_observations_are_ambient')
    summary={field:link[field] for field in fields}
    summary.update(system='Alderwood',credit=audit['credit'],model_input=False)
    # Oregon Department of State Lands, general lake reference on page 3.
    # Checked against both boundaries in AlgaDoc-origin.py. Never an intake location.
    marker=dict(name=link['source_name'],country='United States',lat=43.915365,lon=-124.100384,
                point_type='lake_reference',coordinate_role='map_only',crs='EPSG:4326',source=link['evidence_urls']['Oregon-waterways.pdf'])
    return k,summary,marker

def prepare():
    root=TASKS/'AlgaDoc-occurrences'
    raw=gzip.decompress((root/'AlgaDoc-occurrences.json.gz').read_bytes())
    audit=json.loads((root/'AlgaDoc-audit.json').read_bytes())
    if hashlib.sha256(raw).hexdigest()!=audit['raw_json_sha256']:
        raise ValueError('Occurrence archive differs from audited evidence')
    records=json.loads(raw)
    as_of=dt.date.fromisoformat(records['as_of'])
    if records['version']!=1 or as_of>utc():raise ValueError('Occurrence date or schema')
    index={};seen=set();all_codes=set();taxon_days=0
    for k,rows in records['lakes'].items():
        if str(int(k))!=k or int(k)<=0 or not rows:raise ValueError(k)
        by_source=Counter();dates=set();codes=set();pairs=set()
        for r in rows:
            key=(r['source'],r['id'])
            d=r['date']
            source=records['sources'][r['source']]
            if (key in seen or not key[1] or not source['license'].endswith('/by/4.0/')
                or not dt.date(2023,1,1)<=dt.date.fromisoformat(d)<=as_of
                or r['code'] not in records['taxa'] or r['method'] not in records['methods']):
                raise ValueError((k,key))
            seen.add(key);dates.add(d);codes.add(r['code']);by_source[r['source']]+=1
            pairs.add((r['code'],d))
        all_codes.update(codes);taxon_days+=len(pairs)
        index[k]=dict(records=len(rows),lake_days=len(dates),first=min(dates),last=max(dates),
                      taxa=len(codes),codes=sorted(codes),sources=dict(by_source),model_input=False)
    total=dict(first=min(a['first']for a in index.values()),last=max(a['last']for a in index.values()),
               records=len(seen),lakes=len(index),lake_days=sum(a['lake_days']for a in index.values()),
               taxa=len(all_codes),taxon_lake_days=taxon_days)
    if total!=audit['total']:raise ValueError('Taxon coverage differs from reviewed evidence')
    markers=json.loads((root/'AlgaDoc-centres.json').read_bytes())
    for k,m in markers.items():
        if (k not in index or not -90<=m['lat']<=90 or not -180<=m['lon']<=180
                or m['point_type'] not in ('point_on_surface','centroid') or not m['source']
                or m['geometry_id']!=k or m['coordinate_role']!='map_only' or m['crs']!='EPSG:4326'
                or m['country'] not in {records['sources'][s]['country'] for s in index[k]['sources']}
                or (m.get('name') and not m.get('name_source'))):
            raise ValueError(('Review location',k))
    source_id,source,marker=source_link()
    markers.setdefault(source_id,marker)
    return dict(lakes=index,totals=total,sources=records['sources'],geometry=records['geometry'],
                as_of=records['as_of'],markers=markers,plant_sources={source_id:source})

if __name__=='__main__':
    output=prepare()
    save('dated-taxa',output)
    print(output['totals'],len(output['markers']))
