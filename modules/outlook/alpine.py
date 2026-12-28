"""AlgaDoc snapshot of Eawag's lake-subset statistics. Keep algorithms and dates explicit."""
import gzip,zipfile,hashlib,json,datetime as dt,math,re,os
from collections import Counter,defaultdict
from pathlib import Path
import numpy as np
from .archive import DATA,day,iso
from .forecast import read,utc
from .field import save
from .alplakes_collect import ROOT,S3,API,FEEDS,GIT

from .alpine_live import DETAILS, COLS, CREDIT, clean
def digest(b):return hashlib.sha256(b).hexdigest()

def crosscheck(records):
    # Pair on acquisition date only. Algorithms on the same platform are correlated.
    out={}
    with zipfile.ZipFile(DATA/'AlgaDoc-measurements.zip')as z:
        for k,rows in records.items():
            i=k.split('/')[1]
            if not k.startswith('chla/')or 'olci/'+i not in z.NameToInfo:continue
            by_date={r[0]:r for r in json.loads(z.read('olci/'+i)) if r[1]>=max(3,.25*r[2]) and .01<=r[3]<=300}
            pairs=[(r[0],r[1],by_date[r[0]][3])for r in rows if r[0]in by_date]
            if not pairs:continue
            diff=[(x-y)for d,x,y in pairs]
            out[i]=dict(n=len(pairs),first=pairs[0][0],last=pairs[-1][0],mae=round(float(np.mean(np.abs(diff))),4),
                median_difference=round(float(np.median(diff)),4),transfer=False)
    return out

def build(only=None):
    # Freeze only complete product rounds. A file missing during a later build
    # cannot quietly erase a previously published series.
    raw_links=(ROOT/'links.json').read_bytes()
    links=json.loads(raw_links)
    if len({r['id']for r in links.values()})!=len(links):raise ValueError('Non-unique lake mapping')
    directory=json.loads((ROOT/'remotesensing.json').read_bytes())
    protocol=json.loads((ROOT/'schema.json').read_bytes())['info']['description']
    assert 'https://creativecommons.org/licenses/by/4.0/'in protocol
    units={s['parameter']:a['unit']for a in json.loads((ROOT/'satellite_metadata.json').read_bytes())for s in a['sources']}
    items={};index={};audit={};inputs={}
    for sensor,v in FEEDS:
        if only and v not in only:continue
        assert units[v].replace('mg m-3','mg/m³')==DETAILS[v][2]
        paths={k:ROOT/'scenes'/sensor/k/(v+'.json')for k in links if v in directory.get(k,{}).get(sensor,[])}
        if any(not p.exists()for p in paths.values()):
            print('pending',v,sum(p.exists()for p in paths.values()),len(paths));continue
        count=Counter();dates=set();ids=set()
        for k,p in sorted(paths.items()):
            marker=links[k]
            i=marker['id']
            assert i.isdigit() and int(i)>0 and marker['key']==k and .8<=marker['area_ratio']<=1.25
            assert marker['overlap'] is None or min(marker['overlap'])>=.75
            raw=p.read_bytes()
            inputs[str(p.relative_to(ROOT))]=digest(raw)
            rows=clean(json.loads(raw),k,v,count)
            if not rows:continue
            new=[r for r in rows if r[0]>='2023-01-01']
            if not new:continue
            items[v+'/'+i]=rows
            a=index.setdefault(i,dict(location=marker,series={}))
            metric,label,unit=DETAILS[v][:3]
            a['series'][v]=dict(start=new[0][0],end=new[-1][0],n=len(new),latest=new[-1],metric=metric,
                 months=len({r[0][:7] for r in new}),name=label,unit=unit,satellite=sensor,source=S3+sensor+'/'+k+'/'+v+'.json')
            ids.add(i)
            dates.update((i,r[0])for r in new)
        days=[d for i,d in dates]
        audit[v]=dict(lakes=len(ids),countries=len({index[i]['location']['country']for i in ids}),
             lake_days=len(days),start=min(days,default=None),end=max(days,default=None),skipped=dict(count))
        print(v,audit[v])
    if not items:raise ValueError('Incomplete Alplakes collection')
    checks=crosscheck(items)
    for i,q in checks.items():index[i]['oc3_vs_nn']=q
    target=DATA/'AlgaDoc-alpine.zip'
    if target.exists():
        with zipfile.ZipFile(target)as z:
            assert set(z.namelist())<=set(items)
            for name in z.namelist():
                assert {r[0]for r in json.loads(z.read(name))}<={r[0]for r in items[name]}
    with zipfile.ZipFile(target.with_suffix('.part'),'w')as z:
        for key,rows in sorted(items.items()):
            z.writestr(zipfile.ZipInfo(key),json.dumps(rows,allow_nan=False,separators=(',',':')),compress_type=zipfile.ZIP_DEFLATED)
    target.with_suffix('.part').replace(target)
    save('alpine-index',index)
    result=dict(issued=str(utc()),lakes=len(index),credit=CREDIT,license='https://creativecommons.org/licenses/by/4.0/',
        api=API+'/docs',parameters=GIT+'satellite_metadata.json',archive_sha256=digest(target.read_bytes()),
        mapping_sha256=digest(raw_links),series=audit,columns=COLS,
        footprint='One Eawag lake subset per day. The fraction of valid pixels refers to this image subset, not the entire lake.',
        use='Monitoring only. No substitution into Lakes_cci or GLCD. Satellite Secchi estimates and field depths stay separate.',
        comparisons=dict(lakes=len(checks),days=sum(a['n']for a in checks.values()),same_sensor=True,transfer=False))
    (DATA/'AlgaDoc-alpine.json').write_text(json.dumps(result,ensure_ascii=False,indent=1))
    proof=dict(inputs=inputs,links=links,geometry={p.name:digest(p.read_bytes())for p in sorted((ROOT/'coast').glob('*.json'))})
    (DATA.parent/'reference/AlgaDoc-Alplakes-inputs.json.gz').write_bytes(gzip.compress(json.dumps(proof,ensure_ascii=False,sort_keys=True).encode(),mtime=0))
    print(result['comparisons'])

if __name__=='__main__':build()
