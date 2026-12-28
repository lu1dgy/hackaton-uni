"""AlgaDoc · match a restored cache to the offline inputs referenced by this release."""
import argparse
import collections
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def document(path):
    raw=path.read_bytes()
    return json.loads(gzip.decompress(raw) if path.suffix=='.gz' else raw)


def check(base):
    counts=collections.Counter()
    base=base.resolve(strict=True)

    def actual(group,rel,expected):
        p=(base/rel).resolve(strict=True)
        if not p.is_relative_to(base) or not p.is_file():
            raise ValueError('Expected an ordinary file in the restored tree')
        with p.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=expected:
                raise ValueError('Changed input '+str(rel))
        counts[group]+=1

    final=ROOT/'tasks/AlgaDoc-optical/AlgaDoc-stage4/AlgaDoc-final'
    history=document(final/'AlgaDoc-optical-history.json.gz')
    audit=document(final/'AlgaDoc-series-audit.json')
    if audit['stats']!=history['stats'] or history['issues']:
        raise ValueError('Inconsistent optical history')
    for key,digest in history['inputs_sha256'].items():
        prefix,name=key.split('/',1)
        folder={'research':'research','optical':'parallel/AlgaDoc-optical'}[prefix]
        actual('Sentinel-2',Path(folder)/name,digest)
    actual('station snapshot',Path('parallel/AlgaDoc-optical/AlgaDoc-stage4')/audit['station_snapshot'],audit['station_sha256'])

    field=ROOT/'tasks/AlgaDoc-field/AlgaDoc-v3'
    meta=document(field/'AlgaDoc-audit.json')
    sources={r['key']:r['sha256'] for r in meta['inputs']}
    raw=(field/'AlgaDoc-field.csv.gz').read_bytes()
    if hashlib.sha256(raw).hexdigest()!=meta['sha256']['field.csv.gz']:
        raise ValueError('Field index changed')
    records=csv.DictReader(io.StringIO(gzip.decompress(raw).decode('utf-8-sig')))
    for name in sorted({row[k] for row in records for k in ('source_file','geometry_file')}):
        actual('field',Path('parallel/AlgaDoc-field')/('AlgaDoc-'+name),sources[name])

    hydro=Path('research/AlgaDoc-hydrodynamics')
    refs=ROOT/'modules/outlook/reference'
    alps=document(refs/'AlgaDoc-Alplakes-inputs.json.gz')
    if alps['links']!=document(base/hydro/'links.json'):
        raise ValueError('Alplakes lake identifiers changed')
    for k,v in alps['inputs'].items():
        actual('Alplakes',hydro/k,v)
    for k,v in alps['geometry'].items():
        actual('Alplakes shoreline',hydro/'coast'/k,v)
    ready=Path('parallel/AlgaDoc-global3/ready')
    files=document(base/ready/'AlgaDoc-manifest.json')['files']
    import zipfile
    with zipfile.ZipFile(refs/'AlgaDoc-GLCD3.zip') as z:
        shipped=json.loads(z.read('AlgaDoc-manifest.json'))['files']
        if any(files.get(i)!=record for i,record in shipped.items()):
            raise ValueError('GLCD archive does not cover the published series')
    for i,r in files.items():
        actual('GLCD3',ready/(i+'.npz'),r['sha256'])
    print(json.dumps(dict(checked=sum(counts.values()),files=counts,errors=0)))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cache',type=Path,help='Restored folder containing research/ and parallel/')
    check(parser.parse_args().cache)
