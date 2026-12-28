"""Verify AlgaDoc taxon evidence independently of the import and without network access."""
import csv
from collections import Counter
from datetime import date
import gzip
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def proof():
    events={}
    ids={}
    queries=set()
    with ZipFile(HERE/'AlgaDoc-evidence.zip') as z:
        index=json.loads(z.read('AlgaDoc-manifest.json'))
        points={(s,tuple(xy)):(attr,status,ref) for s,xy,attr,status,ref in json.loads(z.read('AlgaDoc-points.json'))}
        for name,meta in index['pages'].items():
            body=z.read('AlgaDoc-'+name)
            require(hashlib.sha256(body).hexdigest()==meta['sha256'] and len(body)==meta['size'], name)
            page=json.loads(body)
            if name.startswith('fi-events-'):
                for event in page['value']:
                    require(event['eventID'] not in events,'Repeated KPLANK visit')
                    events[event['eventID']]=event
            elif name.startswith('fi-names'):
                for record in page['value']:
                    key=('FI',record['occurrenceID'])
                    require(key not in ids,'Repeated KPLANK record')
                    ids[key]=record
            elif name.startswith(('gb-no-','gb-ug-')):
                country=name.split('-')[1].upper()
                if country=='NO':queries.add(name.split('-')[2])
                for record in page['results']:
                    key=(country,str(record['key']))
                    if key in ids:require(ids[key]==record,'Conflicting GBIF records')
                    ids[key]=record
    return events,ids,points,queries


def check():
    scientific={s['code']:s['scientific_name'] for s in json.loads((ROOT/'modules/risk/species.json').read_bytes())}
    raw=gzip.decompress((HERE/'AlgaDoc-occurrences.json.gz').read_bytes())
    report=json.loads((HERE/'AlgaDoc-audit.json').read_bytes())
    require(hashlib.sha256(raw).hexdigest()==report['raw_json_sha256'],'Output checksum')
    result=json.loads(raw)
    events,ids,points,queries=proof()
    require(len(scientific)>=89 and scientific=={k:v['name'] for k,v in result['taxa'].items()}
            and queries==set(scientific),'Missing or changed reference taxa')
    keys=set();samples=set();hits=Counter();sites=set();days=set();names=set();years=Counter()
    for lake,observations in result['lakes'].items():
        require(lake.isdigit() and observations,'Missing lake')
        for r in observations:
            src,code,rid=r['source'],r['code'],r['id']
            x=ids[src,rid]
            scientific_name=scientific[code]
            require((src,rid) not in keys, 'Reused occurrence')
            require(date(2023,1,1)<=date.fromisoformat(r['date'])<date(2026,12,27),'Outside snapshot dates')
            require(not x.get('identificationQualifier') and x['taxonRank'].lower()=='species','Uncertain species')
            require(r['method'] in result['methods'],'Missing observation type')
            if src=='FI':
                e=events[r['event']]
                require(e['eventDate'][:10]==r['date'] and e['habitat']=='Lake' and e['type']=='stationVisit'
                        and x['samplingID']==e['samplingID'] and str(x['sampleID'])==r['sample']
                        and e['waterQualityStationID']==x['waterQualityStationID']==int(r['station'])
                        and x['scientificName']==scientific_name and x['basisOfRecord'].lower()=='materialsample'
                        and x['occurrenceStatus']=='present' and rid.startswith(e['eventID']+'-Sample_'+r['sample']+'-')
                        and e['geodeticDatum']=='WGS84','Invalid KPLANK sample')
            else:
                e=x
                require(x['countryCode']==src and x['eventDate']==r['date'] and x['eventID']==r['event']
                        and x['occurrenceID']==r['original_id'] and x['occurrenceStatus'] in ('PRESENT','DETECTED')
                        and x['species']==scientific_name and x['taxonomicStatus']=='ACCEPTED'
                        and x['scientificName']==x['acceptedScientificName']==r['scientific_name_gbif']
                        and x['basisOfRecord']=='HUMAN_OBSERVATION' and x['organismQuantity']>0
                        and x['license']=='http://creativecommons.org/licenses/by/4.0/legalcode','GBIF mismatch')
                if src=='NO':
                    require('planteplankton' in x['organismQuantityType'].lower()
                            and x['eventID'].split('-')[0]==r['station'],'Norwegian monitoring type')
                else:
                    require(src=='UG' and x['organismQuantityType']=='mm^3 L^-1','Ugandan survey type')
            xy=float(e['decimalLongitude']),float(e['decimalLatitude'])
            attr,status,ref=points[src,xy]
            require(status=='interior' and str(attr['Hylak_id'])==lake and ref,'Geometry assignment')
            identity=(src,xy,r['event'],r.get('sample'),code)
            require(identity not in samples,'Duplicate event identification')
            keys.add((src,rid));samples.add(identity);hits[code]+=1;sites.add((code,lake))
            days.add((lake,r['date']));names.add((code,lake,r['date']));years[r['date'][:4]]+=1
    for code,taxon in result['taxa'].items():
        require(taxon['records']==hits[code] and taxon['lakes']==sum(c==code for c,lake in sites),code)
    require(years==report['years'] and len(days)==report['total']['lake_days']
            and len(names)==report['total']['taxon_lake_days'] and len(keys)==report['total']['records'],
            'Coverage mismatch')
    with (ROOT/'modules/outlook/data/AlgaDoc-outlook.csv').open(encoding='utf-8-sig') as fh:
        catalogue={r['hydrolakes'] for r in csv.DictReader(fh)}
    in_scope=catalogue & result['lakes'].keys()
    print('Verified',len(keys),'dated records,',len(days),'lake-days,',len(hits),'taxa,',len(result['lakes']),'lakes')
    print('Overlap with current Outlook catalogue',len(in_scope),'lakes,',
          sum(len(result['lakes'][lake]) for lake in in_scope),'records')


if __name__=='__main__':
    check()
