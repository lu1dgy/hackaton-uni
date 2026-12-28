"""Small serial AlgaDoc downloads. Fetch public attributes only, without infrastructure coordinates."""
import argparse
import csv
from datetime import date, datetime, timezone
import io
import runpy
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.parse import urlencode, urlparse

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
CACHE=Path.home()/'.cache/algadoc/parallel/AlgaDoc-exchange'
MODEL=runpy.run_path(str(HERE/'AlgaDoc-exchange.py'))
SOURCE, FIELDS = MODEL['HYDRO'], MODEL['FIELDS']


def content(name,url,limit=900_000,refresh=False):
    import requests
    CACHE.mkdir(exist_ok=True,parents=True)
    if not re.fullmatch(r'[a-zA-Z0-9_.-]+',name) or urlparse(url).scheme!='https':raise ValueError(name)
    path=CACHE/('AlgaDoc-'+name)
    meta=path.with_suffix(path.suffix+'.meta')
    if meta.is_file() and path.is_file() and not refresh:
        info=json.loads(meta.read_bytes())
        data=path.read_bytes()
        if info['url']!=url or info['sha256']!=hashlib.sha256(data).hexdigest():
            raise ValueError('Different URL or file '+name)
        return data
    if sum(f.stat().st_size for f in CACHE.iterdir())+limit>25_000_000:raise ValueError('Cache budget')
    for attempt in range(3):
        time.sleep(0.65+attempt*3)
        try:
            with requests.get(url,headers={'User-Agent':'AlgaDoc lake water data research'},timeout=(10,40),
                              stream=True,allow_redirects=False) as r:
                if r.status_code in (429,502,503,504):
                    time.sleep(8)
                    continue
                if r.status_code!=200:raise ValueError(f'{name} HTTP {r.status_code}')
                data=bytearray()
                for chunk in r.iter_content(32768):
                    data.extend(chunk)
                    if len(data)>limit:raise ValueError('Response too large '+name)
                if name.endswith('.json'):
                    body=json.loads(data)
                    if isinstance(body,dict) and ('error' in body or body.get('exceededTransferLimit')):
                        raise ValueError('Partial or invalid response '+name)
                path.write_bytes(data)
                meta.write_text(json.dumps(dict(url=url,sha256=hashlib.sha256(data).hexdigest(),
                    accessed=datetime.now(timezone.utc).isoformat(timespec='seconds'))))
                return bytes(data)
        except (requests.ConnectionError,requests.Timeout):
            if attempt==2:raise
    raise IOError(name)


def catalog():
    with (ROOT/'modules/outlook/data/AlgaDoc-outlook.csv').open(encoding='utf-8-sig') as stream:
        ids=[int(r['hydrolakes']) for r in csv.DictReader(stream)]
    if not ids or len(ids)!=len(set(ids)) or not all(i>0 for i in ids):raise ValueError('Invalid catalogue')
    return sorted(ids)


def hydro(ids, group_size=184):
    params={'f':'json','outFields':FIELDS,'returnGeometry':'false','orderByFields':'Hylak_id'}
    start=0
    while start<len(ids):
        group=ids[start:start+group_size]
        url=SOURCE+'?'+urlencode(dict(params,where='Hylak_id IN ('+','.join(map(str,group))+')'))
        if len(url)>2090:
            group_size=164
            group=ids[start:start+group_size]
            url=SOURCE+'?'+urlencode(dict(params,where='Hylak_id IN ('+','.join(map(str,group))+')'))
        if len(url)>2090:raise ValueError('HydroLAKES query too long')
        start+=len(group)
        name='hydro-'+hashlib.sha256(url.encode()).hexdigest()[:16]+'.json'
        data=json.loads(content(name,url))
        found=[x['attributes'] for x in data['features']]
        if (sorted(r['Hylak_id']for r in found)!=group
            or any(set(r)!=set(FIELDS.split(',')) for r in found)):
            raise ValueError('Incomplete or unexpected HydroLAKES attributes')
        yield name,found


def project_ons(raw,end):
    source=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')),delimiter=';')
    if not set(MODEL['ONS_COLS']).issubset(source.fieldnames):
        raise ValueError('Unexpected ONS schema')
    out=io.StringIO()
    writer=csv.DictWriter(out,fieldnames=MODEL['ONS_COLS'],delimiter=';',lineterminator='\n',extrasaction='ignore')
    writer.writeheader()
    wanted={r[2] for r in MODEL['BR'].values()}
    for row in source:
        if row['id_reservatorio'].strip() in wanted and date.fromisoformat(row['din_instante'])<=end:
            writer.writerow(row)
    return out.getvalue().encode()


def main():
    parser=argparse.ArgumentParser(description='Prepare checked public inputs. Never edit product data.')
    parser.add_argument('--extra',type=Path,help='JSON {HydroLAKES ID: country} to add after country verification')
    parser.add_argument('--extend',action='store_true',help='Add IDs from current AlgaDoc catalogue')
    parser.add_argument('--until',type=date.fromisoformat,default=date(2026,12,26))
    parser.add_argument('--refresh',action='store_true',help='Download operator files again, allowing revisions')
    args=parser.parse_args()
    end=args.until
    if not date(2026,10,1)<=end<=date(2026,12,31):
        parser.error('Update the year-specific inputs before changing the release year.')
    dest=MODEL['INPUTS']
    extra={}
    if dest.is_file():
        previous, prior=MODEL['load_inputs'](dest)
        extra=previous['extra_countries']
        ids=set(previous['ids'])
    else:
        prior={}
        ids=set(catalog())
    if args.extend:
        ids.update(catalog())
    if args.extra:
        extra.update(json.loads(args.extra.read_bytes()))
    ids.update(map(int,extra))
    manifest=dict(ids=sorted(ids),extra_countries=extra,cutoff=end.isoformat(),files={})
    blobs={}
    def cached(name,local=None,projection=None):
        path=CACHE/('AlgaDoc-'+(local or name))
        raw=path.read_bytes()
        meta=json.loads(path.with_suffix(path.suffix+'.meta').read_bytes())
        if meta['sha256']!=MODEL['sha'](raw):raise ValueError('Cache verification '+name)
        if projection:
            raw=projection(raw,end)
            meta.update(original_sha256=meta['sha256'],sha256=MODEL['sha'](raw),fields=MODEL['ONS_COLS'])
        manifest['files'][name]=meta
        blobs[name]=raw
    # Preserve frozen page boundaries when adding IDs, and avoid re-downloading them.
    fetched=set()
    for name,raw in prior.items():
        if name.startswith('hydro-'):
            blobs[name]=raw
            manifest['files'][name]=previous['files'][name]
            fetched.update(r['attributes']['Hylak_id']for r in json.loads(raw)['features'])
    # Existing cache can bootstrap initial snapshot in a different order than a changing catalogue.
    if not prior:
        for path in sorted(CACHE.glob('AlgaDoc-hydro-*.json')):
            found={r['attributes']['Hylak_id'] for r in json.loads(path.read_bytes())['features']}
            if found.issubset(ids) and not found&fetched:
                cached(path.name.removeprefix('AlgaDoc-'))
                fetched.update(found)
    for name,rows in hydro(sorted(ids-fetched)):
        cached(name)
    content('ons-2026.csv',MODEL['ONS_URL'],12_000_000,refresh=args.refresh)
    cached('ons-2026.csv',projection=project_ons)
    for site in MODEL['US']:
        for name,url in MODEL['us_urls'](site,end).items():
            local=(end.isoformat()+'-'+name) if 'daily' in name and end!=date(2026,12,26) else name
            content(local,url,120_000,refresh=args.refresh)
            cached(name,local)
    output=CACHE/'AlgaDoc-pending.zip'
    with ZipFile(output,'w') as z:
        blobs['manifest.json']=MODEL['encode'](manifest,True)
        for name,raw in sorted(blobs.items()):
            info=ZipInfo('AlgaDoc-'+name)
            info.external_attr=0o100644<<16
            z.writestr(info,raw,compress_type=ZIP_DEFLATED,compresslevel=9)
    _,audit=MODEL['build'](output)
    dest.write_bytes(output.read_bytes())
    print('Prepared',dest.name,len(ids),'IDs',audit['n_values'],'dated values')


if __name__=='__main__':
    main()
