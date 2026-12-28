"""Public, dated sample evidence. No inferences of present-day occupancy, bloom or toxicity."""
import argparse
from collections import Counter, defaultdict
from datetime import date
import gzip
import hashlib
import json
from pathlib import Path
import re
import runpy
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
FI=runpy.run_path(str(HERE/'AlgaDoc-acquire.py'))
GB=runpy.run_path(str(HERE/'AlgaDoc-sources.py'))
GEO=runpy.run_path(str(HERE/'AlgaDoc-geometry.py'))
CACHE=FI['CACHE']
PROOF=HERE/'AlgaDoc-evidence.zip'
OUT=HERE/'AlgaDoc-occurrences.json.gz'
AUDIT=HERE/'AlgaDoc-audit.json'
SPECIES={r['code']:r['scientific_name'] for r in json.loads((ROOT/'modules/risk/species.json').read_bytes())}
CODES={name:code for code,name in SPECIES.items()}
LICENSE='https://creativecommons.org/licenses/by/4.0/'
SOURCES={
    'FI':dict(country='Finland',title='KPLANK',creator='Finnish Environment Institute (Syke)',
              url='https://luontotieto.syke.fi/aineisto/kasviplanktontietojarjestelma-kplank/',
              license=LICENSE,record=FI['FI']+"Occurrence('{id}')?$select=occurrenceID,scientificName,taxonRank",
              event=FI['FI']+"Event('{event}')?$select=eventID,eventDate",
              note='Quantitative phytoplankton monitoring. Material sample identified to species.'),
    'NO':dict(country='Norway',title='Vannmiljø – artsforekomster',creator='Miljødirektoratet, Norwegian Environment Agency',
              url='https://doi.org/10.15468/u35j52', license=LICENSE,record='https://www.gbif.org/occurrence/{id}',
              note='Phytoplankton monitoring reported by the agency as human observations via GBIF.'),
    'UG':dict(country='Uganda',title='Lake Mulehe and Lake Chahafi phytoplankton survey, June 2026',
              creator='Olokotum M, Nakiyende H, Magezi G, Kawuma S, Naisanga M. National Fisheries Resources Research Institute',
              url='https://doi.org/10.15468/bzeace',license=LICENSE,record='https://www.gbif.org/occurrence/{id}',
              note='Phytoplankton biovolume observations via GBIF. GBIF assumes WGS84. Lake names come from the survey.')
}
METHODS={'sample':'Quantitative phytoplankton sample','biomass':'Biomass record',
         'presence':'Occurrence record','count':'Count record','volume':'Biovolume record',
         'carbon':'Cell carbon record'}
NO_METHODS={'Biomasse planteplankton (takson) per volumenhet':'biomass',
            'Forekomst av arter/taksa planteplankton':'presence',
            'Individantall planteplankton (takson) per volumenhet':'count',
            'Planteplankton cellekarbon (takson) per volumenhet':'carbon'}


def require(condition,msg):
    if not condition:
        raise ValueError(msg)


def compact(x):
    return json.dumps(x,separators=(',',':'),sort_keys=True,ensure_ascii=False,allow_nan=False).encode()


def point(row):
    return float(row['decimalLongitude']),float(row['decimalLatitude'])


def initial(online):
    """Restrict duplicate requests and verify public water-survey source identity."""
    pages={}
    for p,records in FI['fi_events'](online):
        pages[p]=records
    for p,records in FI['fi_observations'](online):
        pages[p]=records
    for p,code,records in GB['nor_occurrences'](SPECIES,online):
        pages[p]=records
    for p,records in GB['ug_occurrences'](online):
        pages[p]=records
    for src,key in [('UG',GB['UGANDA']),('NO',GB['NORWAY'])]:
        name='gb-ds-'+key+'.json'
        data=GB['dataset'](key) if online else json.loads((CACHE/('AlgaDoc-'+name)).read_bytes())
        require(data['key']==key and SOURCES[src]['url'].endswith(data['doi']) and
                data['license']=='http://creativecommons.org/licenses/by/4.0/legalcode',name)
        pages[name]=[]
    return pages


def fi_rows(pages,counts,points):
    events={}
    for name,items in pages.items():
        if name.startswith('fi-events-'):
            for r in items:
                uid=r['samplingID']
                require(uid not in events and r['eventID']==f'Sampling_{uid}'
                        and r['type']=='stationVisit' and r['habitat']=='Lake', 'Invalid visit ID')
                events[uid]=r
                xy=point(r)
                if r['geodeticDatum']=='WGS84' and 18<=xy[0]<=32 and 59<=xy[1]<=71:
                    points[xy]=max(200, points.get(xy,0), r.get('coordinateUncertaintyInMeters') or 0)
    seen=set()
    for name,items in pages.items():
        if not name.startswith('fi-names'):continue
        for r in items:
            rid=r['occurrenceID']
            require(rid not in seen, 'Reused KPLANK occurrence')
            seen.add(rid)
            event=events.get(r['samplingID'])
            if not event:
                counts['outside_lake_visits']+=1
                continue
            if (r['scientificName'] not in CODES or r['taxonRank']!='species' or r['identificationQualifier']
                    or r['occurrenceStatus']!='present' or r['basisOfRecord'].lower()!='materialsample'):
                counts['name_or_basis']+=1
                continue
            eid=event['eventID']
            prefix=eid+'-Sample_'+str(r['sampleID'])+'-SubSample_'
            require(r['waterQualityStationID']==event['waterQualityStationID'] and r['sampleID']
                    and re.fullmatch(prefix+r'[0-9]+',r['eventID'])
                    and rid.startswith(r['eventID']+'-Taxon_'+str(r['taxonID'])+'-'),rid)
            xy=point(event)
            if event['geodeticDatum']!='WGS84' or xy not in points:
                counts['invalid_coordinates']+=1
                continue
            day=event['eventDate'][:10]
            require('2023-01-01'<=str(date.fromisoformat(day))<'2026-12-27',day)
            record=dict(source='FI',date=day,code=CODES[r['scientificName']],id=rid,event=eid,
                        station=str(r['waterQualityStationID']),sample=str(r['sampleID']),method='sample')
            yield xy, record


def gb_rows(pages,src,counts,points):
    dataset={'UG':GB['UGANDA'],'NO':GB['NORWAY']}[src]
    seen=set()
    for name,items in pages.items():
        if not name.startswith('gb-'+src.lower()+'-'):continue
        for r in items:
            xy=point(r)
            if src=='UG':points[xy]=200
            require(r['datasetKey']==dataset and r['license']=='http://creativecommons.org/licenses/by/4.0/legalcode',
                    'Unexpected dataset or license')
            if r['key'] in seen:
                counts['same_gbif_key']+=1
                continue
            seen.add(r['key'])
            species=r.get('species')
            if (species not in CODES or r['taxonRank']!='SPECIES' or r.get('identificationQualifier')
                    or r.get('taxonomicStatus')!='ACCEPTED' or not r.get('scientificName')
                    or r['scientificName']!=r.get('acceptedScientificName')
                    or not (r['scientificName']+' ').startswith(species+' ')
                    or (src=='NO' and name.split('-')[2]!=CODES[species])):
                counts['name_or_rank']+=1
                continue
            allowed={'COORDINATE_ROUNDED','COUNTRY_DERIVED_FROM_COORDINATES','CONTINENT_DERIVED_FROM_COORDINATES'}
            if src=='UG':allowed.add('GEODETIC_DATUM_ASSUMED_WGS84')
            if (r['countryCode']!=src or r.get('geodeticDatum')!='WGS84' or set(r.get('issues',[]))-allowed
                    or r['occurrenceStatus'] not in ('DETECTED','PRESENT') or not r.get('occurrenceID')
                    or not r.get('eventID') or r['basisOfRecord']!='HUMAN_OBSERVATION'
                    or not (r.get('organismQuantity') or 0)>0):
                counts['quality_or_basis']+=1
                continue
            day=r['eventDate']
            if (day!=str(date(r['year'],r['month'],r['day'])) or not ('2023-01-01'<=day<'2026-12-27')):
                counts['unknown_or_ineligible_day']+=1
                continue
            if src=='NO':
                method=NO_METHODS.get(r.get('organismQuantityType'))
                site=r['eventID'].split('-')[0]
                if not (method and site.isdigit() and r.get('locality')=='VannlokalitetID:'+site
                        and r['eventID'].startswith(site+'-'+day.replace('-',''))
                        and 0<(r.get('coordinateUncertaintyInMeters') or 0)<=2000):
                    counts['ambiguous_monitoring_record']+=1
                    continue
                points[xy]=max(points.get(xy,100),r['coordinateUncertaintyInMeters'])
            else:
                method='volume'
                if not (r.get('organismQuantityType')=='mm^3 L^-1' and r.get('waterBody') in ('Lake Mulehe','Lake Chahafi')
                        and r['eventID'].endswith('-'+r['waterBody'].split()[-1]+'-'+day.replace('-',''))):
                    counts['ambiguous_survey_event']+=1
                    continue
                site=None
            record=dict(source=src,date=day,code=CODES[species],id=str(r['key']),event=r['eventID'],method=method,
                        scientific_name_gbif=r['scientificName'],original_id=r['occurrenceID'])
            if site:record['station']=site
            yield xy,record


def candidates(pages):
    counts={k:Counter() for k in SOURCES}
    positions={k:{} for k in SOURCES}
    rows=list(fi_rows(pages,counts['FI'],positions['FI']))
    for code in ['NO','UG']:
        rows.extend(gb_rows(pages,code,counts[code],positions[code]))
    return rows,positions,counts


def aggregate(rows,links,counts):
    data=defaultdict(list)
    seen=set()
    for xy,r in sorted(rows,key=lambda item:(item[1]['date'],item[1]['code'],item[1]['id'])):
        src=r['source']
        attr,status,key=links[src,xy]
        if status!='interior':
            counts[src]['location_'+status]+=1
            continue
        lake=str(attr['Hylak_id'])
        if src=='UG' and attr['Country']!='Uganda':
            counts[src]['country_conflict']+=1
            continue
        # An event may cover several sites. Keep distinct positions, never duplicate a sample and species.
        identity=(src,xy,r['event'],r.get('sample'),r['code'])
        if identity in seen:
            counts[src]['same_event_taxon_position']+=1
            continue
        seen.add(identity)
        data[lake].append(r)
    return data


def summary(records):
    return dict(records=len(records),lakes=len({i for i,r in records}),
                lake_days=len({(i,r['date']) for i,r in records}),
                taxon_lake_days=len({(i,r['date'],r['code']) for i,r in records}),
                taxa=len({r['code'] for i,r in records}),first=min((r['date'] for i,r in records),default=None),
                last=max((r['date'] for i,r in records),default=None))


def package(data,counts):
    entries=[(lake,r) for lake,rows in data.items() for r in rows]
    taxa={}
    for code,name in SPECIES.items():
        these=[(i,r) for i,r in entries if r['code']==code]
        taxa[code]=dict(name=name,records=len(these),lakes=len({i for i,r in these}))
    payload=dict(version=1,as_of='2026-12-28',scope='Dated monitoring records only. No inference of current presence, bloom or toxin production.',
                 geometry='HydroLAKES, Messager et al. (2016), CC BY 4.0. Point-in-polygon matching and shore exclusions by AlgaDoc.',
                 geometry_url='https://www.hydrosheds.org/products/hydrolakes',
                 sources=SOURCES,methods=METHODS,taxa=taxa,lakes=data)
    audit=dict(total=summary(entries),by_source={s:summary([(i,r) for i,r in entries if r['source']==s]) for s in SOURCES},
               years=Counter(r['date'][:4] for i,r in entries),skipped=counts,
               raw_json_sha256=hashlib.sha256(compact(payload)).hexdigest())
    return payload,audit


def point_list(links):
    return [[src,list(xy),attr,state,key] for (src,xy),(attr,state,key) in sorted(links.items())]


def archive(pages,links,refs):
    stage=PROOF.with_suffix('.zip.tmp')
    manifest={'pages':{},'polygons':refs}
    with ZipFile(stage,'w') as z:
        def add(name,raw):
            z.writestr(ZipInfo(name),raw,ZIP_DEFLATED)
        for key,ref in sorted(refs.items()):
            if key.startswith('AlgaDoc-occurrences/'):
                content=(CACHE.parent/key).read_bytes()
                require(hashlib.sha256(content).hexdigest()==ref['sha256'],key)
                add(key,content)
        for name in sorted(pages):
            path=CACHE/('AlgaDoc-'+name)
            info=json.loads(path.with_suffix('.json.meta').read_bytes())
            contents=path.read_bytes()
            require(hashlib.sha256(contents).hexdigest()==info['sha256'] and info['size']==len(contents),name)
            require(info['url'].startswith((GB['GBIF'],FI['FI'])),name)
            manifest['pages'][name]=info
            add(path.name,contents)
        add('AlgaDoc-points.json',compact(point_list(links)))
        add('AlgaDoc-manifest.json',compact(manifest))
    stage.replace(PROOF)


def verify_archive(geometry, field):
    pages={}
    with ZipFile(PROOF) as z:
        manifest=json.loads(z.read('AlgaDoc-manifest.json'))
        for name,info in manifest['pages'].items():
            data=z.read('AlgaDoc-'+name)
            require(hashlib.sha256(data).hexdigest()==info['sha256'],name)
            obj=json.loads(data)
            pages[name]=obj.get('value',obj.get('results',[]))
        links={(src,tuple(xy)):(attr,status,key) for src,xy,attr,status,key in json.loads(z.read('AlgaDoc-points.json'))}
        rows,positions,counts=candidates(pages)
        require(set(links)=={(src,xy) for src,group in positions.items() for xy in group},'Point inventory mismatch')
        if geometry:
            by_source=defaultdict(list)
            for pt,(_,_,key) in links.items():by_source[key].append(pt)
            for key,pts in by_source.items():
                ref=manifest['polygons'][key]
                require(Path(key).parts[0] in ('AlgaDoc-field','AlgaDoc-occurrences') and len(Path(key).parts)==2
                        and Path(key).name.startswith('AlgaDoc-geo-'), 'Invalid source path')
                raw=(field/Path(key).name).read_bytes() if key.startswith('AlgaDoc-field/') else z.read(key)
                require(hashlib.sha256(raw).hexdigest()==ref['sha256'],key)
                ix=GEO['parse'](raw)
                for src,xy in pts:
                    check=GEO['classify'](ix,xy,positions[src][xy])
                    require(check==links[src,xy][:2],f'Geometry mismatch for {src}')
    return package(aggregate(rows,links,counts),counts)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--fetch',action='store_true',help='Fill public source cache, reusing verified responses')
    mode.add_argument('--build',action='store_true',help='Build from the existing public data cache')
    parser.add_argument('--geometry',action='store_true',help='Recheck source polygons and distances to shores')
    parser.add_argument('--field',type=Path,default=CACHE.parent/'AlgaDoc-field')
    args=parser.parse_args()
    if args.fetch or args.build:
        pages=initial(args.fetch)
        rows,positions,counts=candidates(pages)
        if args.fetch:
            for src,xy in positions.items():GEO['download'](xy,src)
            return
        links,refs=GEO['assign'](positions)
        payload,audit=package(aggregate(rows,links,counts),counts)
        archive(pages,links,refs)
        OUT.write_bytes(gzip.compress(compact(payload),mtime=0))
        AUDIT.write_text(json.dumps(audit,indent=2,sort_keys=True)+'\n')
    received,report=verify_archive(args.geometry,args.field)
    require(gzip.decompress(OUT.read_bytes())==compact(received),'Snapshot differs from source data')
    require(json.loads(AUDIT.read_bytes())==report,'Incorrect audit file')
    print(report['total'],report['by_source'])


if __name__=='__main__':
    main()
