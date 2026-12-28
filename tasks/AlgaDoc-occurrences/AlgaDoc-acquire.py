"""Build or recheck a public KPLANK water monitoring snapshot."""
import json
import runpy
from pathlib import Path
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
REQ = runpy.run_path(str(HERE/'AlgaDoc-requests.py'))
FI, CACHE, get = (REQ[k] for k in ('FI','CACHE','get'))
NAMES = [r['scientific_name'] for r in json.loads((ROOT/'modules/risk/species.json').read_bytes())]
START, END = '2023-01-01','2026-12-27'
FIELDS = {
    'Event': 'eventID,parentEventID,samplingID,waterQualityStationID,eventDate,habitat,type,'
             'decimalLatitude,decimalLongitude,geodeticDatum,coordinateUncertaintyInMeters,datasetName',
    'Occurrence': 'eventID,occurrenceID,scientificName,taxonRank,identificationQualifier,occurrenceStatus,'
                  'basisOfRecord,waterQualityStationID,samplingID,sampleID,taxonID'
}


def fi_pages(group, table, condition, online):
    url = FI + table + '?' + urlencode({'$filter':condition,'$select':FIELDS[table],
        '$orderby':'samplingID' if table == 'Event' else 'occurrenceID'})
    for index in range(45):
        if not url.lower().startswith((FI+table+'?').lower()):
            raise ValueError('Unexpected Finnish page URL')
        name = f'fi-{group}-{index:02}.json'
        payload = get(name,url) if online else (CACHE/('AlgaDoc-'+name)).read_bytes()
        page = json.loads(payload)
        yield name,page['value']
        url = page.get('odata.nextLink')
        if not url:
            break
    else:
        raise ValueError('Finnish paging limit')


def fi_events(online=False):
    cond = f"eventDate ge datetimeoffset'2022-12-31T20:00:00Z' and eventDate lt datetimeoffset'{END}T00:00:00Z' and habitat eq 'Lake'"
    yield from fi_pages('events','Event',cond,online)


def fi_observations(online=False):
    events=[item for _,rows in fi_events(online) for item in rows]
    low, high = min(x['samplingID'] for x in events), max(x['samplingID'] for x in events)
    for start in range(0,len(NAMES),16):
        cond = " or ".join("scientificName eq '"+n.replace("'","''")+"'" for n in NAMES[start:start+16])
        where = f"samplingID ge {low} and samplingID le {high} and ({cond})"
        yield from fi_pages(f'names{start:02}','Occurrence',where,online)
