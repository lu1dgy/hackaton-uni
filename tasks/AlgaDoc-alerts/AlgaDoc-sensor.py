"""AlgaDoc. Pack the approved intake channel for an independent in-browser replay."""
import csv,gzip,hashlib,io,json
from datetime import datetime
from pathlib import Path

HERE=Path(__file__).resolve().parent
SOURCE=HERE.parent/'AlgaDoc-optical/AlgaDoc-hourly'
OUT=HERE.parents[1]/'design/globe/assets/AlgaDoc-sensor.json'

def main():
    evidence=json.loads((HERE/'AlgaDoc-intake.json').read_bytes())
    meta=json.loads((SOURCE/'AlgaDoc-intake.json').read_bytes())
    raw=(SOURCE/'AlgaDoc-intake.csv.gz').read_bytes()
    assert hashlib.sha256(raw).hexdigest()==meta['sha256']==evidence['input_sha256']
    series=evidence['primary']
    station=meta['series'][series]
    assert station['station']=='USGS-072632996' and meta['parameter']=='32315'
    rows={}
    for row in csv.DictReader(io.StringIO(gzip.decompress(raw).decode())):
        if row['series']!=series:continue
        t=datetime.fromisoformat(row['utc'])
        assert t<=datetime.fromisoformat(row['modified_utc'])<=datetime.fromisoformat(meta['cutoff'])
        hour=int(t.timestamp()//3600)
        value=float(row['rfu'])
        assert hour not in rows and hour*3600==t.timestamp() and 0<=value<float('inf')
        rows[hour]=value
    assert len(rows)==evidence['sites'][series]['observed_hours']
    doc=dict(station=station['station'],reference_url=station['url'],timezone=station['timezone'],
             parameter=meta['parameter'],unit='RFU',archive_sha256=meta['sha256'],series=series,
             quality='USGS Approved, no qualifiers. UTC hours since 1970-01-01 and relative fluorescence.',
             readings=sorted(rows.items()))
    OUT.write_text(json.dumps(doc,allow_nan=False,separators=(',',':'))+'\n')
    print(len(rows),OUT.name)

if __name__=='__main__':main()
