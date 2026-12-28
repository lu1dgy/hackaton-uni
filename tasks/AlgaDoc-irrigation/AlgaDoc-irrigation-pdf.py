"""Check original Hebrew lab certificates by physical cell positions, independently of text order."""
import argparse
from datetime import date
from pathlib import Path
import runpy
import re
import json
import hashlib
from collections import Counter
import pdfplumber

HERE=Path(__file__).resolve().parent
fetch=runpy.run_path(str(HERE/'AlgaDoc-irrigation-fetch.py'))
SOURCES=HERE/'AlgaDoc-irrigation-sources.json'
HEBREW={
    'adamit-shomrat':['שמרת אדמית','אדמית שמרת'],'adamit-aramshe':['אדמית ערמשה','אדמית ערמאשה'],
    'usha':['אושה'],'afek':['אפק'],'beit-haemek':['בית העמק'],'gaaton':['געתון'],
    'damon':['דמון'],'yasur':['יסעור'],'kfar-masaryk':['מסריק','כפר מסריק'],
    'lohamei-hagetaot':['לוחמי הגטאות'],'hakoren':['הקורן','קורן'],'shlomi':['שלומי'],'shomrat':['שמרת']}
WATER={'ph':('pH',237,'4500-H'),'conductivity':('E.C.',255,'2510-B'),
       'nitrate_n':('N-NO3',374,'4500-NO3'),'ammonium_n':('N-NH4',391,None),
       'kjeldahl_n':('Nkj',408,None),'total_p':('P',425,None),'chloride':('Cl',289,'4500-Cl'),
       'sodium':('Na',527,None),'sar':('SAR',544,None)}
QUALITY={'tss':('1409','2540','15'),'cod':('1413','5220','150'),
         'bod5':('1411','5210','15'),'turbidity':('NTU',None,None)}
MG_L="'ל/ג\"מ"

def require(ok,message):
    if not ok:raise ValueError(message)

def cell(words,left,right,top,half=4.8):
    return [w['text']for w in words if left<=w['x0']<right and abs(w['top']-top)<half]

def hebrew(s):
    return re.sub('[^א-ת]','',s)

def check_name(record,words):
    panel=record['panel']
    limits={'q':(300,411,199),'w':(355,482,176),'m':(320,499,298)}
    s=hebrew(''.join(cell(words,*limits[panel],half=7.0))[::-1])
    s=re.sub(r'^(?:חלקה|מאגר|מיקולחין|קולחין)','',s)
    require(s in [hebrew(name) for name in HEBREW[record['site']]],'site name')

def check_dates(record,words):
    kind=record['panel']
    spec={'q':(350,420,232,344,'%d.%m.%Y','%d.%m.%Y'),
          'w':(10,81,110,139,'%d/%m/%y','%d/%m/%y'),
          'm':(20,162,297,20,'%d/%m/%Y','%d-%m-%Y')}
    left,right,start,pub,fmt,fmt2=spec[kind]
    require(date.fromisoformat(record['date']).strftime(fmt)in cell(words,left,right,start),'collection date')
    entries=cell(words,left,right,pub)
    if record['report_date']:
        require(date.fromisoformat(record['report_date']).strftime(fmt2) in entries,'report date')
    else:
        require(not any(re.search(r'\d{2}\.\d{2}\.\d{4}',w) for w in entries),'report date missing in extract')
    require(record['code']in [w['text'] for w in words],'sample number')

def check_values(record,words):
    kind=record['panel']
    if kind=='w':
        for k,(label,y,method) in WATER.items():
            require(label in cell(words,416,545,y),k+' label')
            if k not in ('ph','sar'):
                unit='dS/m'if k=='conductivity'else MG_L
                require(unit in cell(words,354,414,y),k+' unit')
            if method:require(method in cell(words,220,315,y),k+' method')
            got=cell(words,103,181,y)
            if k in record['excluded']:
                require(k=='nitrate_n' and got==['0.5','>'],'unexpected nitrate marker')
                continue
            raw=record['values'][k]
            require(got==[raw.rstrip('*')],k+' result')
            marked=any('*'in t for t in cell(words,535,580,y))
            require(marked==raw.endswith('*'),k+' scope')
        # Compare the published mass and equivalent columns and the SAR row.
        # These arithmetic checks never replace a reported value.
        sodium,chloride,hardness=[float(cell(words,103,181,y)[0]) for y in (306,272,323)]
        value=lambda k:float(record['values'][k].rstrip('*'))
        require(abs(sodium*23-value('sodium'))<.1,'sodium unit cross-check')
        require(abs(chloride*35.45-value('chloride'))<.6,'chloride unit cross-check')
        require(hardness>0 and abs(sodium/(hardness/2)**.5-value('sar'))<.01,'SAR cross-check')
    if kind=='q':
        for k,(label,method,limit) in QUALITY.items():
            matches=[w for w in words if w['text']==label and w['top']>490]
            if k not in record['values']:
                require(k=='turbidity'and not matches,'unexpected turbidity')
                continue
            require(len(matches)==1,k+' unique row')
            y=matches[0]['top']
            require(cell(words,285,340,y)==[record['values'][k]],k+' result')
            require(('NTU' if k=='turbidity' else MG_L)in cell(words,353,403,y),k+' unit')
            if method:
                require(method in cell(words,145,214,y),k+' method')
                require(limit in cell(words,220,279,y),k+' separate limit')
    if kind=='m':
        marks=sorted([w['top']for w in words if w['text']=='mg/L' and 250<w['x0']<311])
        require(len(marks)==2,'metal units')
        for k,expected,top,method in zip(('chloride','sodium'),('כלורידים','נתרן'),marks,('4500Cl-','3120B')):
            require(hebrew(expected) in hebrew(''.join(cell(words,454,585,top))[::-1]),k+' metal row')
            require(cell(words,354,422,top)==[record['values'][k]],k+' reported result')
            require(any(w['text']==method and 438<w['top']<548 for w in words),k+' metal method')
        require('≤250' in cell(words,180,230,marks[0]),'separate chloride limit')

def verify(record,location):
    with pdfplumber.open(location,pages=[1])as doc:
        words=doc.pages[0].extract_words()
    errors=[]
    for fn in (check_name,check_dates,check_values):
        try:fn(record,words)
        except ValueError as e:errors.append(str(e))
    if errors:raise ValueError(', '.join(errors))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write-manifest',action='store_true')
    parser.add_argument('--partial',action='store_true')
    args=parser.parse_args()
    rows=json.loads(fetch['EVIDENCE'].read_bytes())['analyses']
    counts=Counter()
    hashes={}
    for row in rows:
        p=fetch['local'](row)
        if not p.exists():
            counts['missing']+=1
            continue
        try:
            verify(row,p)
        except ValueError as err:
            print(row['site'],row['panel'],row['code'],str(err))
            counts['unverified']+=1
            continue
        counts['reports']+=1
        counts['measurements']+=len(row['values'])
        counts['unresolved_limit_signs']+=len(row['excluded'])
        hashes[row['panel']+'-'+row['code']]=hashlib.sha256(p.read_bytes()).hexdigest()
    print(dict(counts))
    if args.partial:return
    require(counts['reports']==len(rows) and len(set(hashes.values()))==len(rows),'not all reports verified')
    obj=dict(sha256_by_panel_and_sample=hashes,checks=dict(counts),parser='pdfplumber physical cell coordinates')
    if args.write_manifest:
        SOURCES.write_text(json.dumps(obj,indent=2,sort_keys=True)+'\n')
    else:
        require(obj==json.loads(SOURCES.read_bytes()),'published certificate or manifest changed')
if __name__=='__main__':main()
