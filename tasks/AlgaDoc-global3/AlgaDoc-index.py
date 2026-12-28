"""Validate the lake index from a pinned release. Ranges skip the 406 MB polygon layer."""
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil
import zipfile

import requests
import shapefile

ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).parent
STAGE=Path.home()/'.cache/algadoc/parallel/AlgaDoc-global3'
URL='https://zenodo.org/api/records/22913019/files/Lake_info_part3.zip/content'
TOTAL=421717046
CATALOG=ROOT/'AlgaDoc-site/public/AlgaDoc-outlook.csv'
DOI='10.5281/zenodo.22913019'


def byte_range(lo,hi):
    with requests.get(URL,headers={'Range':f'bytes={lo}-{hi}','Accept-Encoding':'identity'},stream=True,timeout=(15,120)) as r:
        if r.status_code!=206 or r.headers.get('Content-Range')!=f'bytes {lo}-{hi}/{TOTAL}':
            raise IOError('unexpected ZIP range')
        block=r.raw.read(hi-lo+1)
        if len(block)!=hi-lo+1:raise IOError('short response')
        return block


def read_index():
    STAGE.mkdir(parents=True,exist_ok=True)
    dbf=STAGE/'AlgaDoc-index.dbf'
    subset=STAGE/'AlgaDoc-index.zip'
    if not subset.exists():
        partial=subset.with_suffix('.part')
        with partial.open('wb') as f:
            f.write(byte_range(0,13496211))
            f.seek(421648000)
            f.write(byte_range(421648000,TOTAL-1))
        partial.replace(subset)
    with zipfile.ZipFile(subset) as z:
        entry=z.getinfo('Lake_info_part3/Lake_info_part3.dbf')
        if entry.file_size!=181411809 or entry.CRC!=760171649:raise ValueError('different release')
        with z.open(entry) as src,dbf.open('wb') as dst:
            shutil.copyfileobj(src,dst)
    return dbf


def run():
    dbf=read_index()
    with CATALOG.open(encoding='utf-8-sig') as f:
        records={int(r['hydrolakes']):r for r in csv.DictReader(f) if r['hydrolakes'].isdigit()}
    out={}
    with shapefile.Reader(dbf=str(dbf),encodingErrors='strict')as t:
        if len(t)!=463968:raise ValueError('invalid DBF count')
        seen=set()
        for r in t.iterRecords(fields=['Hylak_id','Filepath','Part','Archive','N_files']):
            i,name,p,key,n=r
            if i in seen or n!=1 or p!=3 or not re.fullmatch(r'\d{7}-\d{7}\.tar\.zst',key):
                raise ValueError(i)
            seen.add(i)
            if not int(key[:7])<=i<=int(key[8:15]) or name!=f'{key[:-8]}/GLCD250-MOD_{i:07}.nc':
                raise ValueError(name)
            if i in records:out.setdefault(key,[]).append(i)
    if len(seen)!=463968:raise ValueError('missing identifiers')
    value={'doi':DOI,'dbf_crc32':760171649,'catalogue_sha256':hashlib.sha256(CATALOG.read_bytes()).hexdigest(),
           'catalogue_ids':len(records),'archive_ids':len(seen),'matched_ids':sum(map(len,out.values())),
           'matches':{k:sorted(ids)for k,ids in sorted(out.items())}}
    (HERE/'AlgaDoc-index.json').write_text(json.dumps(value,sort_keys=True,separators=(',',':'))+'\n')
    print(value['matched_ids'],'matching IDs, not yet observations.')
    for k,v in sorted(out.items()):
        print(k,len(v),len({records[i]['country']for i in v}),sum(bool(records[i]['p14'] or records[i]['p30'])for i in v))


if __name__=='__main__':run()
