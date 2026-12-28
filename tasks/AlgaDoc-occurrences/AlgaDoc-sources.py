"""Read public dataset titles and licenses, with no contacts."""
from pathlib import Path
import runpy,json
REQ=runpy.run_path(str(Path(__file__).with_name('AlgaDoc-requests.py')))
GBIF='https://api.gbif.org/v1/'
def dataset(key):
    def select(d):
        return {k:d.get(k) for k in ('key','title','doi','license','type','publishingOrganizationTitle','version')}
    return json.loads(REQ['get']('gb-ds-'+key+'.json',GBIF+'dataset/'+key,200000,fields=select))

NORWAY='46293000-ddd1-4c32-a1e7-b5e793223ecd'
KEEP='key datasetKey occurrenceID eventID eventDate eventTime year month day decimalLatitude decimalLongitude coordinateUncertaintyInMeters geodeticDatum countryCode stateProvince waterBody basisOfRecord taxonRank genus species scientificName verbatimScientificName verbatimTaxonRank taxonomicStatus acceptedScientificName identificationQualifier occurrenceStatus organismQuantity organismQuantityType measurementUnit license references locality issues catalogNumber lastInterpreted '.split()

def trimmed(x):
    return dict(count=x['count'],offset=x['offset'],limit=x['limit'],endOfRecords=x['endOfRecords'],results=[{k:r[k] for k in KEEP if k in r} for r in x['results']])

def nor_occurrences(names, online=False):
    from urllib.parse import urlencode
    for code, scientific_name in names.items():
        for offset in range(0,3000,200):
            params=dict(datasetKey=NORWAY,scientificName=scientific_name,year='2023,2026',hasCoordinate='true',
                hasGeospatialIssue='false',occurrenceStatus='PRESENT',license='CC_BY_4_0',basisOfRecord='HUMAN_OBSERVATION',
                limit=200,offset=offset)
            filename=f'gb-no-{code}-{offset}.json'
            url=GBIF+'occurrence/search?'+urlencode(params)
            if online:
                raw=REQ['get'](filename,url,2000000,fields=trimmed)
            else:
                raw=(REQ['CACHE']/('AlgaDoc-'+filename)).read_bytes()
            obj=json.loads(raw)
            yield filename,code,obj['results']
            if obj['endOfRecords']:
                if obj['offset']+len(obj['results'])!=obj['count']:
                    raise ValueError('Truncated Norwegian result')
                break
        else:
            raise ValueError('Norwegian paging limit')

UGANDA='e12c4bbc-649d-4987-a4bb-ac02b8ca8b8b'

def ug_occurrences(online=False):
    from urllib.parse import urlencode
    for offset in range(0,1000,200):
        params=dict(datasetKey=UGANDA,year='2026',hasCoordinate='true',
            hasGeospatialIssue='false',occurrenceStatus='PRESENT',license='CC_BY_4_0',limit=200,offset=offset)
        filename=f'gb-ug-{offset}.json'
        if online:
            raw=REQ['get'](filename,GBIF+'occurrence/search?'+urlencode(params),2_000_000,fields=trimmed)
        else:
            raw=(REQ['CACHE']/('AlgaDoc-'+filename)).read_bytes()
        obj=json.loads(raw)
        yield filename,obj['results']
        if obj['endOfRecords']:
            if obj['offset']+len(obj['results'])!=obj['count']:
                raise ValueError('Truncated Ugandan result')
            break
    else:
        raise ValueError('Ugandan paging limit')
