"""Archive the public Syke VESLA point temperature records for known AlgaDoc lake stations."""
import datetime as dt
import hashlib
import json
from pathlib import Path
import time
from urllib.parse import urlencode
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
CACHE = Path.home() / '.cache/algadoc/parallel/AlgaDoc-mixing'
SITE = 'https://rajapinnat.ymparisto.fi/api/vesla/2.0/odata/Result_Wide?'
FILE = HERE / 'AlgaDoc-VESLA.zip'


def queries():
    with ZipFile(HERE.parents[1]/'modules/outlook/data/AlgaDoc-field-samples.zip') as z:
        ids = sorted({int(r['station'].split(':')[1]) for i in z.namelist() for r in json.loads(z.read(i))
                      if r['country'] == 'Finland' and r['metric'] == 'temperature' and r['station_kind'] == 'station'
                      and r['sampling'] == 'depth' and r['station'].startswith('VESLA:')})
    for start in range(0, len(ids), 12):
        sites = ids[start:start+12]
        terms = ' or '.join(f'Site_Id eq {s}' for s in sites)
        params = {'$filter': f"({terms}) and Determination_Id eq 383 and AnalyteCode eq 'TEMP' "
                  "and Time ge datetimeoffset'2022-12-31T22:00:00Z' and Time lt datetimeoffset'2026-12-27T00:00:00Z' "
                  "and Site_Wide/EnvironmentType eq 'Lake'",
                  '$select': 'Site_Id,Site,Sampling_id,Time,SampleDepthUpper_m,SampleDepthLower_m,Sample_Id,'
                  'Determination_Id,Flag,Value,Unit,Uncertainty,DeterminationCode,AnalyteCode,'
                  'Site_Wide/CoordEUREFFIN_WGS84_Lat,Site_Wide/CoordEUREFFIN_WGS84_Long,Site_Wide/SiteRadius_m',
                  '$expand': 'Site_Wide', '$orderby': 'Sample_Id,Determination_Id'}
        yield sites, SITE + urlencode(params)


def fetch():
    import requests
    CACHE.mkdir(exist_ok=True, parents=True)
    budget = 90_000_000
    entries = {}
    for group, (sites, url) in enumerate(queries()):
        for page in range(25):
            if not url.startswith(SITE):
                raise ValueError('Unexpected pagination host')
            name = f'AlgaDoc-VESLA-{group:02}-{page:02}.json'
            path = CACHE / name
            meta = path.with_suffix('.meta.json')
            if not meta.exists():
                time.sleep(0.8)
                with requests.get(url, timeout=(10, 45), stream=True, allow_redirects=False,
                                  headers={'User-Agent':'AlgaDoc/1.0 lake temperature research'}) as result:
                    result.raise_for_status()
                    block = bytearray()
                    for chunk in result.iter_content(32768):
                        block.extend(chunk)
                        if len(block) > min(5_000_000, budget):
                            raise ValueError('Download cap')
                    body = json.loads(block)
                    path.write_bytes(block)
                    meta.write_text(json.dumps(dict(url=url, sites=sites, rows=len(body['value']),
                        observed_utc=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
                        sha256=hashlib.sha256(block).hexdigest())))
            info = json.loads(meta.read_text())
            contents = path.read_bytes()
            if info['url'] != url or info['sha256'] != hashlib.sha256(contents).hexdigest():
                raise ValueError(name)
            entries[name] = info
            budget -= len(contents)
            if budget < 0:
                raise ValueError('Archive budget')
            print(name, info['rows'], len(contents), flush=True)
            url = json.loads(contents).get('odata.nextLink')
            if not url:
                break
        else:
            raise ValueError('Pagination cap')
    if not entries:
        raise ValueError('Missing VESLA base data')
    stage = FILE.with_suffix('.zip.tmp')
    with ZipFile(stage, 'w') as z:
        z.writestr(ZipInfo('AlgaDoc-manifest.json'), json.dumps(entries, indent=1), ZIP_DEFLATED)
        for name in entries:
            z.writestr(ZipInfo(name), (CACHE/name).read_bytes(), ZIP_DEFLATED)
    stage.replace(FILE)


if __name__ == '__main__':
    fetch()
