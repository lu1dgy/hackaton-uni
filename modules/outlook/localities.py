"""Independent observation archives. Aggregated trends have no imputed observation day."""
from collections import Counter,defaultdict
from .insitu import Shore
from .field import save
from .archive import CACHE,DATA
from .forecast import read
import datetime as dt,zipfile,json,csv,math,statistics
from openpyxl import load_workbook

def dms(text):
    if not text.isdigit() or len(text)!=6:return
    d,m,s=[int(text[j:j+2]) for j in (0,2,4)]
    if m<60 and s<60:return d+m/60+s/3600

def package():
    shore=Shore()
    by=defaultdict(list)
    index=defaultdict(dict)
    audits={}
    def field(i,metric,date,station,value,unit,depth,method):
        if i:by[i].append([date,station,value,unit,depth,'m',method,1,metric])
    # Ontario reports degrees, minutes, seconds. File stores positive west longitude.
    sites={};samples=[];skips=Counter()
    with (CACHE/'on0').open(encoding='latin1')as f:
        rows=csv.reader(f);next(rows)
        for lake,area,st,part,label,lat,lon,d,secchi in rows:
            try:
                val=float(secchi);dt.date.fromisoformat(d)
                if not 0<val<=100 or not '1900-01-01'<=d<='2025-12-31':raise ValueError
            except ValueError:skips['invalid_value_or_date']+=1;continue
            x,y=dms(lon),dms(lat)
            point=x and y and 74<x<96 and 41<y<57
            i=shore.lake(-x,y)if point else None
            key='Ontario '+st+'-'+part
            samples.append([d,i,key,lake,val,-x if point else None,y if point else None])
            field(i,'secchi',d,key,val,'m','','Secchi disk')
    samples.sort(key=lambda r:r[0])
    save('Ontario',samples)
    audits['Ontario']=dict(n=len(samples),sites=len(set(r[2]for r in samples)),hydro=len(set(r[1]for r in samples if r[1])),
         first=samples[0][0],last=samples[-1][0],recent=sum(r[0]>='2023-01-01'for r in samples),skips=skips,source='Ontario Lake Partner Program 2025')
    groups=defaultdict(lambda:defaultdict(list))
    i=shore.lake(-(91+11/60+13.901/3600),14+42/60+23.182/3600)
    assert i=='870'
    with next(CACHE.glob('new18673028*csv')).open()as f:
        for r in csv.DictReader(f):
            try:
                d=r['date'];dt.date.fromisoformat(d)
                depth=float(r['depth']);v=float(r['temperature'])
                if not -2<=v<=45 or not 0<=depth<=330:continue
            except ValueError:continue
            groups[d][depth].append(v)
    profiles=[];contrasts=[]
    for d,m in sorted(groups.items()):
        for z,vals in sorted(m.items()):
            v=statistics.median(vals)
            profiles.append([d,z,v,len(vals)])
            if z<=2:field(i,'temperature',d,'Weiss G',v,'°C',str(z),'profile')
        if 1 in m and 20 in m:contrasts.append([d,round(statistics.median(m[1])-statistics.median(m[20]),3)])
    save('Atitlan',dict(profiles=profiles,delta_1m_20m=contrasts))
    audits['Atitlan']=dict(n=len(profiles),days=len(groups),first=profiles[0][0],last=profiles[-1][0],contrasts=len(contrasts),source='10.5281/zenodo.18673028')
    index[i]['stratification']=dict(site='Weiss G',depths=[1,20],latest=contrasts[-1],n=len(contrasts))
    for key,records in by.items():
        records.sort(key=lambda r:r[0])
        for metric in {r[-1]for r in records}:
            a=[r for r in records if r[-1]==metric]
            index[key][metric]=dict(n=len(a),latest=a[-1],start=a[0][0],end=a[-1][0])
    with zipfile.ZipFile(DATA/'AlgaDoc-surveys.zip','w',compression=zipfile.ZIP_DEFLATED)as z:
        for i,a in by.items():
            recent=sorted([r for r in a if r[0]>='2023-01-01'])
            if recent:z.writestr(i,json.dumps(recent,separators=(',',':')))
    save('survey-index',index)
    # The African source reports changes over a 25-year interval, not concentration time series.
    africa=[];china=[]
    for code,f in [('East Africa',next(CACHE.glob('new15633094*xlsx'))),('Yangtze',CACHE/'china.xlsx')]:
        w=load_workbook(f,read_only=True,data_only=True)
        rows=w.active.values
        header=next(rows)
        if code=='East Africa':
            for r in rows:
                hit=shore.lake(r[5],r[4])
                key=str(r[1]) if hit==str(r[1]) else None
                africa.append([key,*r])
            save('Africa',dict(header=['verified_HydroLAKES',*header],data=africa))
            audits[code]=dict(sites=len(africa),countries=Counter(r[4]for r in africa),matched=sum(bool(r[0])for r in africa),source='10.5281/zenodo.15633094')
        else:
            for r in rows:
                hit=shore.lake(r[3],r[2])
                china.append([hit,*r])
            save('Yangtze',dict(header=['interior_HydroLAKES',*header],data=china))
            audits[code]=dict(sites=len(china),matched=sum(bool(r[0])for r in china),source='10.5281/zenodo.17422644')
        w.close()
    (DATA/'AlgaDoc-surveys.json').write_text(json.dumps(audits,indent=1,ensure_ascii=False))
    print(audits)
if __name__=='__main__':package()
