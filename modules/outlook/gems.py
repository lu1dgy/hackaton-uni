"""UNEP GEMS/Water GFQA v3 CC BY. Station provenance and native units remain in the audit archive."""
import csv,io,zipfile,json,math,hashlib,datetime as dt
from collections import Counter,defaultdict
from .insitu import Shore,join,calibration
from .field import save
from .forecast import read
from .archive import DATA,CACHE

GROUPS={'Optical':['TURB','TRANS'],'Pigment':['Chl-a'],'Temperature':['TEMP'],'Water':['TSS'],'Phytoplankton':['Phyt-B'],
        'Flux':['Q-Inst'],'Phosphorus':['TP'],'Other_Nitrogen':['TN'],'Dissolved_Gas':['O2-Dis'],'pH':['pH']}
UNITS={'TURB':'NTU','TRANS':'m','Chl-a':'mg/l','TEMP':'°C','TSS':'mg/l','Phyt-B':'mg/m³','Q-Inst':'m³/s',
       'TP':'mg/l','TN':'mg/l','O2-Dis':'mg/l','pH':'---'}
def load_records():
    source=CACHE/'GFQA.zip'
    check=json.loads((CACHE/'gemmeta').read_text())['files'][0]['checksum']
    with source.open('rb')as f:
        assert 'md5:'+hashlib.file_digest(f,'md5').hexdigest()==check
    shore=Shore()
    links={}
    with zipfile.ZipFile(source)as z:
        def rows(tab):
            it=csv.reader(io.TextIOWrapper(z.open(tab+'.csv'),encoding='latin1'))
            next(it)
            yield from it
        for r in rows('GEMStat_station_metadata'):
            if r[3] not in ('Lake station','Reservoir station'):continue
            try:x,y=float(r[14]),float(r[13])
            except ValueError:continue
            if not -180<=x<=180 or not -90<=y<=90:continue
            links[r[0]]=[shore.lake(x,y),r[2].replace(' (-the )',''),r[3],r[6],r[4],x,y]
    save('GEMS-stations',links)
    results=defaultdict(dict);report={};pairs=defaultdict(lambda:defaultdict(list))
    local=defaultdict(list)
    with zipfile.ZipFile(source)as z,zipfile.ZipFile(DATA/'AlgaDoc-GFQA.zip','w',compression=zipfile.ZIP_DEFLATED,compresslevel=5)as dest:
        dest.writestr('sources.json',json.dumps(links,ensure_ascii=False))
        for group,codes in GROUPS.items():
            tables={k:io.StringIO() for k in codes}
            writers={k:csv.writer(v)for k,v in tables.items()}
            for w in writers.values():w.writerow(['id','date','time','depth_m','method','value','quality','integrated'])
            summary={k:dict(n=0,excluded=Counter(),sites=set(),names=set(),countries=Counter(),dated=Counter(),hydro=set(),quality=Counter(),unit=UNITS[k],start='9999',end='') for k in codes}
            by_lake=defaultdict(list)
            for r in rows(group):
                code=r[4]
                if r[0] not in links or code not in codes:continue
                i,cn,kind,lake,place,*_=links[r[0]]
                s=summary[code]
                if r[6]:s['excluded']['qualifier']+=1;continue
                if r[9] not in ('Good','Fair','Unknown'):s['excluded'][r[9]]+=1;continue
                if r[8]!=UNITS[code]:s['excluded']['unit '+r[8]]+=1;continue
                try:
                    v=float(r[7])
                    date=str(dt.date.fromisoformat(r[1]))
                except ValueError:s['excluded']['parse']+=1;continue
                if not math.isfinite(v) or (v<0 and code!='TEMP') or (code=='TEMP' and not -2<=v<=50) or (code=='pH' and v>14):
                    s['excluded']['range']+=1;continue
                writers[code].writerow([r[0],date,r[2],r[3],r[5],r[7],r[9],r[10]])
                s['quality'][r[9]]+=1;s['n']+=1;s['sites'].add(r[0]);s['countries'][cn]+=1;s['dated'][date[:4]]+=1
                s['start']=min(date,s['start']);s['end']=max(date,s['end'])
                if lake:s['names'].add((cn,lake))
                if not i:continue
                s['hydro'].add(i)
                by_lake[(i,code)].append((date,r[0],r[3],v,r[9],r[5],r[10]))
                if code=='Chl-a' and r[9] in ('Good','Fair') and not r[10]:
                    try:depth=float(r[3])
                    except ValueError:continue
                    if 0<=depth<=2 and v>0:pairs[(i,r[0])][date].append(v*1000)
            for key,stream in tables.items():
                dest.writestr(key+'.csv',stream.getvalue())
                s=summary[key]
                for k in ('hydro','sites','names'):s[k]=len(s[k])
                report[key]=s
                print(key,s['n'],s['sites'],s['hydro'],len(s['countries']),s['start'],s['end'])
            for (i,code),values in by_lake.items():
                values.sort()
                row=values[-1]
                results[i][code]=dict(start=values[0][0],end=row[0],n=len(values),stations=len(set(r[1] for r in values)),latest=row,unit=UNITS[code])
                if code in ('TEMP','TRANS','TURB','Chl-a'):
                    local[i].extend([[r[0],r[1],code,*r[2:]] for r in values if r[0]>='2023-01-01'])
    with zipfile.ZipFile(DATA/'AlgaDoc-GEMS-recent.zip','w',compression=zipfile.ZIP_DEFLATED)as z:
        for i,rows in local.items():
            if rows:z.writestr(i,json.dumps(sorted(rows),separators=(',',':')))
    matches={}
    tests=[]
    for (i,code),samples in pairs.items():
        for sensor in ('cci','olci','glcd'):
            x=join(i,samples,sensor)
            if not x:continue
            matches[f'{i}/{code}/{sensor}']=x
            assessment=calibration(x)
            tests.append((i,sensor,code,assessment))
            results[i].setdefault('calibration',[]).append([sensor,code,assessment])
    save('GEMS-pairs',matches)
    save('GEMS-index',results)
    summary=dict(stations=len(links),linked_stations=sum(bool(v[0]) for v in links.values()),linked_lakes=len(results),metrics=report,
                 pairs=sum(len(m) for m in matches.values()),testable=sum('test' in r for i,s,c,r in tests),
                 passed=[[i,s,c,r] for i,s,c,r in tests if r.get('passed')])
    (DATA/'AlgaDoc-GEMS-audit.json').write_text(json.dumps(summary,indent=1,ensure_ascii=False))
    print('coincident',summary['pairs'],summary['testable'],len(summary['passed']))
if __name__=='__main__':load_records()
