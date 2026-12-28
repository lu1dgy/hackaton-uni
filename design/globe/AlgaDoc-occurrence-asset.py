"""Build the public taxon-record index from the audited archive without bundling source pages."""
import argparse
from datetime import date
import hashlib
import json
import gzip
from pathlib import Path
from urllib.parse import urlsplit
from collections import Counter

BASE=Path(__file__).resolve().parent
DIR=BASE.parents[1]/'tasks/AlgaDoc-occurrences'
ASSET=BASE/'assets/AlgaDoc-occurrences.json'
ALLOWED={'www.gbif.org','rajapinnat.ymparisto.fi','luontotieto.syke.fi','doi.org','creativecommons.org','www.hydrosheds.org'}


def check_url(url):
    info=urlsplit(url)
    if info.scheme!='https' or info.netloc not in ALLOWED:raise ValueError('Unexpected public source')


def build():
    raw=gzip.decompress((DIR/'AlgaDoc-occurrences.json.gz').read_bytes())
    audit=json.loads((DIR/'AlgaDoc-audit.json').read_bytes())
    if hashlib.sha256(raw).hexdigest()!=audit['raw_json_sha256']:raise ValueError('Unverified observations')
    data=json.loads(raw)
    catalogue=json.loads((BASE/'assets/AlgaDoc-taxa.json').read_bytes())
    if data['version']!=1 or len(catalogue)<89 or {i:r['name'] for i,r in data['taxa'].items()}!={i:r['name'] for i,r in catalogue.items()}:
        raise ValueError('Taxon catalogue differs')
    obj={key:data[key]for key in ('version','as_of','scope','geometry','geometry_url','sources','methods')}
    check_url(obj['geometry_url'])
    obj['lakes']={}
    obj['names']={i:r['name'] for i,r in data['taxa'].items() if r['records']}
    by_code=Counter()
    pairs=set()
    for i,rows in data['lakes'].items():
        if str(int(i))!=i or not rows:raise ValueError('Lake identifier')
        ordered=sorted(rows,key=lambda r:(r['date'],r['code'],r['source'],r['id']),reverse=True)
        obs=[]
        for row in ordered:
            d,code,s,key,method=(row[k]for k in ('date','code','source','id','method'))
            source=data['sources'][s]
            if not key or method not in data['methods'] or code not in catalogue:raise ValueError('Unlinked occurrence')
            if not date(2023,1,1)<=date.fromisoformat(d)<date.fromisoformat(data['as_of']):raise ValueError('Invalid date')
            for field in ('url','record','event','license'):
                if field in source:check_url(source[field].format(**row))
            by_code.update([code])
            pairs.add((i,d))
            obs.append([d,code,s,key,method,row.get('event') if 'event' in source else None,row.get('station')])
        obj['lakes'][i]=obs
    if any(by_code[i]!=row['records']for i,row in data['taxa'].items()):raise ValueError('Taxon count')
    length=[len(obj['lakes']),len(pairs),len(by_code),sum(by_code.values())]
    if length!=[audit['total'][k]for k in ('lakes','lake_days','taxa','records')]:raise ValueError('Audit totals')
    return (json.dumps(obj,ensure_ascii=False,separators=(',',':'))+'\n').encode()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    blob=build()
    if args.check:
        if ASSET.read_bytes()!=blob:raise ValueError('Rebuild AlgaDoc-occurrences.json')
    else:ASSET.write_bytes(blob)
    print('Verified',ASSET.name,len(blob),'bytes')
