"""Targeted public chemistry records. All caches except this package are read only."""
from pathlib import Path
from urllib.parse import urlencode
from collections import Counter
from hashlib import sha256
import csv,gzip,io,json,zipfile,runpy,sys
ROOT=Path(__file__).resolve().parent
A=runpy.run_path(str(ROOT/'AlgaDoc-fetch.py'));C=A['C'];get=A['get'];raw=A['raw']
OLD=C.parent/'AlgaDoc-field';TW=C.parent/'AlgaDoc-recent'
R=C.parents[1]/'research'
D=ROOT.parents[2]/'modules/outlook/data'
YEARS=('2023','2024','2025','2026')
GFQA=('Other_Nitrogen','Oxidized_Nitrogen','Phosphorus','Dissolved_Gas','Electrical_Conductance','pH')
def previous(k):return OLD/('AlgaDoc-'+k)
def links():
    return json.load(gzip.open(D/'AlgaDoc-GEMS-stations.json.gz'))
def act():
    with previous('ausite.csv').open() as f:
        ids=sorted([r['siteid']for r in csv.DictReader(f)if any(x in r['sitename']for x in ('Lake ',' Reservoir',' Pond'))])
    variables=['Total Nitrogen as N','Total Phosphorus as P','Nitrite + Nitrate as N','Ammonia as N','Dissolved Oxygen','pH','Electrical Conductivity @ 25°C']
    listq=lambda a:','.join("'"+v+"'"for v in a)
    q={'$where':"date >= '2023-01-01T00:00:00' and date < '2026-12-28T00:00:00' and variable in ("+listq(variables)+") and siteid in ("+listq(ids)+")",'$limit':20000,'$order':'siteid,date,variable,depth'}
    p=get('act.csv','https://www.data.act.gov.au/resource/kcii-s5em.csv?'+urlencode(q),4_000_000)
    with p.open()as f:rows=list(csv.DictReader(f))
    assert len(rows)<20000
    print('Australia',len(rows),Counter((x['variable'],x['unit']) for x in rows),flush=True)
def gems():
    selected=links()
    keys={k.encode() for k,v in selected.items() if v[0]}
    years={y.encode()for y in YEARS}
    with zipfile.ZipFile(R/'GFQA.zip') as z:
        for k in GFQA:
            dst=raw('GFQA-'+k+'.csv.gz')
            if not dst.exists():
                out=io.StringIO(newline='')
                w=csv.writer(out)
                with z.open(k+'.csv')as f:
                    next(f)
                    for n,b in enumerate(f,2):
                        a=b.split(b',',2)
                        if len(a)!=3 or a[0].strip(b'"')not in keys or a[1].strip(b'"')[:4]not in years:continue
                        x,=csv.reader([b.decode('latin1')])
                        assert len(x)==13 and x[0]in selected
                        w.writerow([n]+x)
                tmp=dst.with_suffix('.part')
                tmp.write_bytes(gzip.compress(out.getvalue().encode(),mtime=0))
                tmp.replace(dst)
            rows=list(csv.reader(gzip.open(dst,'rt')))
            print(k,len(rows),Counter((x[5],x[9])for x in rows).most_common(16),Counter(x[2][:4]for x in rows),flush=True)


def gaps():
    selected=links();keys={k.encode()for k,v in selected.items()if not v[0]}
    years={y.encode()for y in YEARS}
    with zipfile.ZipFile(R/'GFQA.zip')as z:
        for k in GFQA:
            dst=raw('missing-'+k+'.csv.gz')
            if not dst.exists():
                out=io.StringIO(newline='');w=csv.writer(out)
                with z.open(k+'.csv') as f:
                    next(f)
                    for n,b in enumerate(f,2):
                        a=b.split(b',',2)
                        if len(a)!=3 or a[0].strip(b'"')not in keys or a[1].strip(b'"')[:4]not in years:continue
                        x,=csv.reader([b.decode('latin1')])
                        assert len(x)==13 and x[0]in selected
                        w.writerow([n]+x)
                tmp=dst.with_suffix('.part')
                tmp.write_bytes(gzip.compress(out.getvalue().encode(),mtime=0));tmp.replace(dst)
            rr=list(csv.reader(gzip.open(dst,'rt')))
            print(k,len(rr),len(set(x[1]for x in rr)),Counter((selected[x[1]][1],selected[x[1]][2][:3]) for x in rr).most_common(12),flush=True)

if __name__=='__main__':
    for t in sys.argv[1:]:{'act':act,'gems':gems,'gaps':gaps}[t]()
