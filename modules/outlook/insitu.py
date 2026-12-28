"""Station and laboratory records retain their source, depth and method.

All matches to catalogue lakes are point-in-polygon with island exclusion and a
shoreline buffer. No closest-lake assignment. Local correction is tested in time.
"""
import datetime as dt,math,zipfile,io,csv,gzip,json
from collections import defaultdict,Counter
from functools import lru_cache
import numpy as np
import shapely
from .archive import DATA,CACHE,iso,day,load
from .field import save
from .forecast import read,archive

class Shore:
    def __init__(self):
        self.ids=[];self.rings=[]
        for path in (CACHE/'shore').glob('*.gz'):
            obj=json.loads(gzip.decompress(path.read_bytes()))
            for feature in obj['features']:
                i=str(feature['attributes']['Hylak_id'])
                for ring in feature['geometry']['rings']:
                    if len(ring)<4:continue
                    geom=shapely.Polygon(ring)
                    if geom.bounds[2]-geom.bounds[0]>180:continue
                    if not geom.is_valid:geom=geom.buffer(0)
                    if not geom.is_empty:self.rings.append(geom);self.ids.append(i)
        self.tree=shapely.STRtree(self.rings)
    @lru_cache(100000)
    def lake(self,x,y):
        if not -180<=x<=180 or not -90<=y<=90:return
        pt=shapely.Point(x,y)
        hits=Counter(self.ids[k] for k in self.tree.query(pt,predicate='within'))
        candidates=[i for i,n in hits.items() if n%2]
        if len(candidates)!=1:return
        i=candidates[0]
        if any(self.rings[k].boundary.distance(pt)<.0015 for k in self.tree.query(shapely.box(x-.002,y-.002,x+.002,y+.002)) if self.ids[k]==i):return
        return i

def gloria(shore):
    out=[]
    with zipfile.ZipFile(CACHE/'GLORIA.zip') as z:
        for row in csv.DictReader(io.TextIOWrapper(z.open('GLORIA_2022/GLORIA_meta_and_lab.csv'),encoding='latin1')):
            if row['Water_body_type']!='1':continue
            try:
                x,y=float(row['Longitude']),float(row['Latitude'])
                d=dt.date.fromisoformat(row['Date_Time_UTC'][:10])
            except ValueError:continue
            def measure(k):
                try:v=float(row[k])
                except ValueError:return None
                if math.isfinite(v) and v>=0:return v
            if not math.isfinite(x) or not math.isfinite(y):x=y=None
            rec=[str(d),shore.lake(x,y) if x is not None else None,row['Country_code'],row['Site_name'],x,y,row['GLORIA_ID'],row['Sample_depth'],row['Chl_method']]
            vals=[measure(k) for k in ('Chla','Turbidity','Secchi_depth','TSS')]
            if any(v is not None for v in vals):out.append(rec+vals)
    save('GLORIA',out)
    return out

def calibration(pairs):
    # Distinct days, chronological split. Repeated field replicates reduced upstream.
    p=sorted(pairs)
    info=dict(n=len(p))
    if not p:return info
    info.update(start=p[0][0],end=p[-1][0])
    if len(p)<18:return info
    days,sat,lab=zip(*p)
    x=np.array(sat);y=np.array(lab)
    k=max(12,int(len(p)*2/3))
    if len(p)-k<6:return info
    correction=float(np.median(np.log((y[:k]+.1)/(x[:k]+.1))))
    corrected=np.maximum(0,(x[k:]+.1)*math.exp(correction)-.1)
    raw=float(np.mean(np.abs(x[k:]-y[k:])))
    adjusted=float(np.mean(np.abs(corrected-y[k:])))
    baseline=float(np.mean(np.abs(np.median(y[:k])-y[k:])))
    from scipy.stats import spearmanr
    rho=float(spearmanr(x[k:],y[k:]).statistic) if min(np.ptp(x[k:]),np.ptp(y[k:]))>0 else None
    passed=bool((rho or 0)>=.4 and adjusted<min(raw,baseline))
    info.update(fit=k,fit_end=days[k-1],test_start=days[k],test=len(p)-k,log_shift=round(correction,6),
                raw_mae=round(raw,4),adjusted_mae=round(adjusted,4),median_mae=round(baseline,4),
                rho=round(rho,4) if rho is not None else None,passed=passed)
    if passed:info['last_test']=[days[-1],float(x[-1]),round(float(corrected[-1]),3),float(y[-1])]
    return info

def join(i,measurements,source='cci'):
    if source=='cci':
        daily={iso(d):v for d,v in load(archive(),i)[:,:2]}
    else:
        with zipfile.ZipFile(DATA/'AlgaDoc-measurements.zip')as z:
            key=source+'/'+i
            if key not in z.NameToInfo:return []
            daily={r[0]:r[3]for r in json.loads(z.read(key))}
    return [[d,float(daily[d]),float(np.median(vals))] for d,vals in sorted(measurements.items()) if d in daily]

def bristol():
    def value(s):
        try:return float(s) if math.isfinite(float(s)) else None
        except ValueError:return None
    daily=defaultdict(list);stamps=Counter();n=0
    tests=Counter();first=last=None
    with zipfile.ZipFile(CACHE/'Bristol.zip') as z:
        filename=next(k for k in z.namelist() if k.endswith('.csv'))
        r=csv.reader(io.TextIOWrapper(z.open(filename)))
        cols=next(r)
        assert cols[3]=='TMP' and cols[6]=='Filtration_Flux'
        for k,row in enumerate(r):
            stamp=dt.datetime.strptime(row[0],'%d/%m/%Y %H:%M')
            if first is None or stamp<first:first=stamp
            if last is None or stamp>last:last=stamp
            stamps[stamp]+=1
            flow,pressure,tmp,orp,fac,flux,perm=map(value,row[1:])
            if None not in (tmp,flux,perm) and tmp>0 and flux>0:
                tests['complete']+=1
                tests['within_5pct_reported_formula']+=int(abs(perm-flux/tmp)<=.05*(flux/tmp))
                tests['matches_difference_002']+=int(abs(perm-(flux-tmp))<.02001)
            # Keep the published values isolated; only direct operational readings enter the daily medians.
            daily[str(stamp.date())].append([flow,pressure,tmp,flux,perm])
            n+=1
    days=[]
    for d,rows in sorted(daily.items()):
        a=np.array(rows,float)
        days.append([d,len(rows),*[round(float(np.nanmedian(col)),4) if np.isfinite(col).any() else None for col in a.T]])
    gap=max((dt.date.fromisoformat(b[0])-dt.date.fromisoformat(a[0])).days-1 for a,b in zip(days,days[1:]))
    save('Bristol',dict(columns=['date','records','flow_m3_h','discharge_bar','tmp_bar','published_flux','published_permeability'],days=days))
    return dict(records=n,unique_timestamps=len(stamps),first=first.isoformat(),last=last.isoformat(),days=len(days),gap_days=gap,consistency=tests)

def run():
    shore=Shore()
    gl=gloria(shore)
    audit={}
    out=defaultdict(dict)
    pairs={}
    for j,key in enumerate(['chl','turbidity','secchi','tss'],9):
        rows=[r for r in gl if r[j] is not None]
        audit[key]=dict(n=len(rows),start=min(r[0]for r in rows),end=max(r[0]for r in rows),countries=dict(Counter(r[2] for r in rows)),
                        named_water_bodies=len(set((r[2],r[3]) for r in rows if r[3])),matched_lakes=len(set(r[1] for r in rows if r[1])))
        for i in set(r[1]for r in rows if r[1]):
            r=sorted([a for a in rows if a[1]==i],key=lambda a:a[0])
            out[i].setdefault('GLORIA',{})[key]=dict(n=len(r),start=r[0][0],end=r[-1][0],latest=r[-1][j],site=r[-1][3])
    for i in ['1414','9']:
        key='GEISHA' if i=='1414' else 'GLERL'
        p=read('match-'+i)
        pairs[key+'/'+i]=p
        out[i].setdefault('calibration',{})[key]=calibration(p)
    for i in list(out):
        by=defaultdict(list)
        for row in gl:
            if row[1]==i and row[9] is not None:by[row[0]].append(row[9])
        p=join(i,by)
        if p:
            pairs['GLORIA/'+i]=p
            out[i].setdefault('calibration',{})['GLORIA']=calibration(p)
    with zipfile.ZipFile(DATA/'AlgaDoc-stations.zip')as z:
        for key in z.namelist():
            if not key.startswith('chlorophyll/'):continue
            i=key.split('/')[1]
            by=defaultdict(list)
            for d,site,v,u,depth,du,*_ in json.loads(z.read(key)):
                if u not in ('ug/L','ug/l','mg/m3'):continue
                # WQP comparisons limited to samples identified as shallow.
                if not depth or du not in ('m','ft','cm'):continue
                try:meters=float(depth)*{'ft':.3048,'m':1,'cm':.01}[du]
                except ValueError:continue
                if 0<=meters<=2:by[d].append(v)
            for source in ['glcd','olci']:
                p=join(i,by,source)
                if p:
                    pairs['WQP-'+source+'/'+i]=p
                    out[i].setdefault('calibration',{})['WQP-'+source]=calibration(p)
    for uid,v in read('NLA').items():
        if not v['lat']:continue
        i=shore.lake(float(v['lon']),float(v['lat']))
        if i:out[i].setdefault('nla',[]).append(uid)
    for code,(x,y,name,data) in read('ICESat2').items():
        i=shore.lake(x,y)
        if i:
            ordered=sorted(data)
            if not ordered:continue
            change=round(ordered[-1][1]-ordered[0][1],3) if len(ordered)>1 else None
            out[i].setdefault('altimetry',[]).append([code,name,len(data),ordered[0][0],ordered[-1][0],ordered[-1][1],change])
    summary=dict(GLORIA=audit,bristol=bristol(),pairs={k:len(v) for k,v in pairs.items()},linked=len(out))
    save('insitu',out);save('paired-field',pairs)
    (DATA/'AlgaDoc-in-situ-audit.json').write_text(json.dumps(summary,indent=1,ensure_ascii=False))
    print('linked',len(out),summary['bristol'],sum(map(len,pairs.values())))
if __name__=='__main__':run()
