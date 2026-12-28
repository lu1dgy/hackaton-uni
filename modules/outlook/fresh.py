"""Assemble and audit post-2022 observations. Never replace NTU by suspended matter."""
import numpy as np
import json,gzip,zipfile,re,math,os,datetime as dt
from collections import defaultdict,Counter
from .archive import load,day,iso
from .forecast import read,archive,DATA,CACHE
from .spatial import utc

START=day('2023-01-01')
def snapshot(paths):
    cutoff=os.environ.get('ALGADOC_ARCHIVE_CUTOFF_NS')
    return sorted(p for p in paths if cutoff is None or p.stat().st_mtime_ns<=int(cutoff))

def olci():
    cases=defaultdict(dict)
    checked=Counter()
    for fn in snapshot(p for folder in ('observations','supplement')for p in (CACHE/'olci'/folder).glob('*/*.json')):
        obj=json.loads(fn.read_text())
        d=day(obj['date'])
        checked.update(obj['checked'])
        for key,record in obj['values'].items():
            n,total,chl,sd,median,tsm,tsd,tmed=record
            current=cases[key].get(d)
            if current and current[1][1]>=n:continue
            if n>=3 and total>=n and n/total>=.1 and chl>0 and tsm>0:
                cases[key][d]=(obj['scene'],[d,n,total,chl,sd,median,tsm,tsd,tmed])
    return {k:np.array([v[1] for _,v in sorted(obs.items())]) for k,obs in cases.items()},checked,cases

def thermal():
    rows=defaultdict(dict)
    checked=Counter()
    from .thermal import read_points,tiles
    original=read_points()
    groups=tiles(original)
    optional={**read('station-interior'),**read('interior')} if (DATA/'AlgaDoc-station-interior.json.gz').exists() else {}
    supplement=tiles({i:v for i,v in optional.items()if i not in original and v})
    denom=Counter()
    for mapping in groups.values():
        for i,coords in mapping.items():denom[i]+=len(coords)
    for mapping in supplement.values():
        for i,coords in mapping.items():denom[i]+=len(coords)
    for path in snapshot(p for folder in ('rows','supplement')for p in (CACHE/'temp'/folder).glob('*/*.json')):
        obj=json.loads(path.read_text())
        extra=path.parent.parent.name=='supplement'
        tile=(int(path.parent.name),int(path.name.split('_')[0]))
        d=path.stem.split('_')[1]
        end=min(day(d)+7,day(d[:4]+'-12-31'))
        for i in (obj.get('ids',[]) if extra else groups[tile]):checked[i]+=1
        for k,(s,q,n,total) in obj['cells'].items():
            if extra and (k in original or k not in supplement[tile] or total!=len(supplement[tile][k])):continue
            sums=rows[k].setdefault(end,[0,0,0])
            sums[0]+=s;sums[1]+=q;sums[2]+=n
    out={}
    for k,history in rows.items():
        daily=[]
        for d,(s,q,n) in sorted(history.items()):
            if n<3 or denom[k]==0 or n<.25*denom[k] or n>denom[k]:continue
            daily.append([d,n,denom[k],round(s/n,4),round(math.sqrt(max(0,q/n-(s/n)**2)),4)])
        if daily:out[k]=np.array(daily)
    return out,checked

def raw_glcd():
    for p in snapshot((CACHE/'modis').glob('*.npz')):
        try:
            with np.load(p,allow_pickle=False) as z:
                x=z['days'].astype(float)
                n=int(z['n'])
        except (ValueError,zipfile.BadZipFile,EOFError):continue
        assert int(p.stem)<=2000
        yield p.stem,x,n
    from .part3 import load_days
    yield from load_days()

def glcd():
    out={}
    meta={}
    for key,x,n in raw_glcd():
        if not len(x):continue
        # Fixed count threshold from historical coverage, independent of the evaluation period.
        ref=x[x[:,0]<day('2017-01-01'),3]
        if not len(ref):continue
        cap=float(np.percentile(ref,95))
        selector=x[:,3]>=max(3,math.ceil(cap/10))
        if not selector.any():continue
        x=x[selector]
        out[key]=np.column_stack((x[:,0],x[:,3],np.full(len(x),cap),x[:,1:3].round(5)))
        meta[key]=dict(footprint=n,p95=round(cap,2))
    return out,meta

def coverage(a):
    new=a[a[:,0]>=START]
    if not len(new):return dict(n=0,prior=len(a))
    return dict(n=len(new),prior=len(a)-len(new),start=iso(new[0,0]),end=iso(new[-1,0]),months=len({iso(d)[:7] for d in new[:,0]}))

def package(*,olci_only=False):
    sat,checked,scenes=olci()
    feeds=[('olci',sat)]
    hchecked={}
    if not olci_only:
        heat,hchecked=thermal()
        gl,meta=glcd()
        feeds.extend([('aqua',heat),('glcd',gl)])
    summary={};support=defaultdict(dict)
    catalogue=set(read('lakes'))|(set(read('more-lakes'))&set(read('GLCD-archive')))|set(read('field-index'))|set(read('optical-sites'))
    months=12*(utc().year-2023)+utc().month
    today=day(utc().isoformat())
    tmp=CACHE/'daily-new.zip'
    all_sites=set()
    with zipfile.ZipFile(tmp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        if olci_only:
            # Never lose a previously published day on a partial research cache.
            # Preserve non-optical feeds and their observation metadata verbatim.
            summary.update(read('observation-audit')['sources'])
            for key,record in read('observation-index').items():
                support[key].update({k:v for k,v in record.items() if k not in ('olci','olci_examined')})
            with zipfile.ZipFile(DATA/'AlgaDoc-measurements.zip') as previous:
                for path in previous.namelist():
                    sensor,key=path.split('/')
                    if sensor!='olci':
                        z.writestr(path,previous.read(path))
                        all_sites.add(key)
                        continue
                    for date,*old,scene in json.loads(previous.read(path)):
                        d=day(date)
                        if d not in scenes[key] or old[0]>scenes[key][d][1][1]:
                            scenes[key][d]=(scene,[d,*old])
                    sat[key]=np.array([pair[1] for _,pair in sorted(scenes[key].items())])
                    checked[key]=max(checked[key],read('observation-index')[key].get('olci_examined',0))
        for name,rows in feeds:
            years=defaultdict(Counter)
            last=[];samples=0;ids=0;recent=0
            for key,a in rows.items():
                entry=coverage(a)
                if not entry['n']:continue
                all_sites.add(key)
                ids+=1
                new=a[a[:,0]>=START]
                for y,c in Counter(iso(d)[:4] for d in new[:,0]).items():
                    years[y]['observations']+=c;years[y]['lakes']+=1
                samples+=len(new)
                recent+=int(today-30<=new[-1,0]<=today)
                last.append(entry['end'])
                values=[[iso(d),int(n),round(total,1),*stats] for d,n,total,*stats in new]
                if name=='olci':
                    for row in values:row.append(scenes[key][day(row[0])][0])
                z.writestr(f'{name}/{key}',json.dumps(values,separators=(',',':'),allow_nan=False))
                covered=sorted({row[0][:7] for row in values})
                missing=[f'{2023+j//12}-{j%12+1:02}' for j in range(months) if f'{2023+j//12}-{j%12+1:02}' not in covered]
                entry.update(latest=values[-1],missing_months=missing,tail=[r for r in values if day(r[0])>=today-40])
                support[key][name]=entry
            summary[name]=dict(lakes=ids,indexed_lakes=len({k for k in support if name in support[k]}&catalogue),days=samples,latest=max(last)if last else None,last30_lakes=recent,annual=years)
            print(name,summary[name])
    tmp.replace(DATA/'AlgaDoc-measurements.zip')
    for k,n in checked.items():support[k]['olci_examined']=n
    for k,n in hchecked.items():support[k]['aqua_examined']=n
    info=dict(through=utc().isoformat(),distinct_lakes=len(all_sites),indexed_lakes=len(all_sites&catalogue),sources=summary)
    (DATA/'AlgaDoc-observation-index.json.gz').write_bytes(gzip.compress(json.dumps(support,separators=(',',':')).encode(),mtime=0))
    (DATA/'AlgaDoc-observation-audit.json').write_text(json.dumps(info,indent=1))
    print('total',len(all_sites))

if __name__=='__main__':
    import sys
    package(olci_only='--olci-only' in sys.argv)
