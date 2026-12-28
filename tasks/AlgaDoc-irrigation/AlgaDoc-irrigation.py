"""Build the English AlgaDoc irrigation records from reviewed numerical facts. No network access."""
import argparse
from collections import Counter
from datetime import date
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import unquote,urlparse

HERE=Path(__file__).resolve().parent
EVIDENCE=HERE/'AlgaDoc-irrigation-evidence.json'
PRODUCT=HERE/'AlgaDoc-irrigation.json'
AUDIT=HERE/'AlgaDoc-irrigation-audit.json'
ISSUED='2026-12-28'
PANELS={'q':'Effluent quality','m':'Chloride and sodium','w':'Irrigation water chemistry'}
LABELS={
 'tss':('Total suspended solids','mg/L'),
 'cod':('Chemical oxygen demand','mg/L'),
 'bod5':('Biochemical oxygen demand (5 days)','mg/L'),
 'turbidity':('Turbidity','NTU'),
 'ph':('pH',''),
 'conductivity':('Electrical conductivity','dS/m'),
 'nitrate_n':('Nitrate nitrogen','mg N/L'),
 'ammonium_n':('Ammonium nitrogen','mg N/L'),
 'kjeldahl_n':('Kjeldahl nitrogen','mg N/L'),
 'total_n':('Total nitrogen','mg N/L'),
 'total_p':('Total phosphorus','mg P/L'),
 'chloride':('Chloride','mg/L'),
 'sodium':('Sodium','mg/L'),
 'sar':('Sodium adsorption ratio',''),
 'chlorophyll_a':('Chlorophyll a','µg/L'),
 'dissolved_oxygen':('Dissolved oxygen','mg/L')}
METHODS={
 'q':{'tss':'SM 2540 D, E','cod':'SM 5220 B, C','bod5':'SM 5210 B','turbidity':None},
 'm':{'sodium':'SM 3120B','chloride':'SM 4500Cl- E'},
 'w':{'ph':'4500-H B','conductivity':'2510-B','nitrate_n':'4500-NO3 B','ammonium_n':None,
      'kjeldahl_n':None,'total_p':None,'chloride':'4500-Cl B','sodium':None,'sar':None}}
NOTES={
 'adamit-shomrat':'The reports use both Adamit–Shomrat and Shomrat–Adamit. Adamit–Aramshe is a separate reservoir.',
 'adamit-aramshe':'This archive contains spring and summer samples. The latest chemistry panel is from August.',
 'usha':'Only samples labelled Usha are included. Reports for the shared Usha–Maccabi reservoir are excluded.',
 'afek':'Samples cover summer and autumn. Nutrient results and the most recent suspended solids result come from different dates.',
 'beit-haemek':'The archive includes effluent samples and separate checks of sodium and chloride.',
 'gaaton':'Only the individually named Ga’aton reservoir is included. Separate inlet and outlet samples for the reservoir group are excluded.',
 'damon':'The effluent reports include direct turbidity readings alongside suspended solids and oxygen demand.',
 'yasur':'Summer and autumn water analyses include three nitrogen measurements and total phosphorus.',
 'kfar-masaryk':'Some reports abbreviate the reservoir name to Masaryk. The operator lists them under Kfar Masaryk.',
 'lohamei-hagetaot':'The archive includes nutrient, conductivity and solids results. The September effluent report has no stated reporting date.',
 'hakoren':'The operator uses both Koren and HaKoren for this reservoir. Samples are kept by their collection date.',
 'shlomi':'The November panel covers sodium and chloride. The latest suspended solids result is from October.',
 'shomrat':'This reservoir has a separate reporting page from Adamit–Shomrat. Their samples are kept apart.'}
def require(condition,msg):
    if not condition:raise ValueError(msg)

def official(url):
    u=urlparse(url)
    return u.scheme=='https' and u.netloc=='maagreyasher.co.il' and not u.params and not u.query

def build(evidence):
    metrics={k:dict(label=v[0],unit=v[1])for k,v in LABELS.items()}
    reports=evidence['analyses']
    require(len(evidence['catalogue'])==13 and {r['id']for r in evidence['catalogue']}==set(NOTES),'catalogue')
    require(all(official(u)for u in [evidence['source_url'],*evidence['panels']]),'index hosts')
    require(len({r['source_url']for r in reports})==len(reports),'repeated document')
    require(len({(r['panel'],r['code'])for r in reports})==len(reports),'repeated sample number')
    require(all(r['site']in NOTES for r in reports),'unknown reservoir')
    product=dict(schema='AlgaDoc-irrigation/1',issued=ISSUED,source_url=evidence['source_url'],
        source='Maagrey Asher Agricultural Water Cooperative',country='Israel',region='Western Galilee',
        scope='Selected 2026 laboratory reports for reclaimed irrigation water.',
        interpretation='These samples do not establish a bloom, biofouling or filter clogging.',
        measurement_note='Dates refer to sample collection. Latest values can come from different samples.',
        accreditation_note='An asterisk in the water chemistry report identifies tests outside the stated accreditation scope.',
        metrics=metrics,reservoirs=[])
    count=Counter()
    excluded=Counter()
    for catalog in evidence['catalogue']:
        key=catalog['id']
        require(official(catalog['source_url']),key+' page host')
        samples=[]
        latest={}
        seen=set()
        for report in sorted([r for r in reports if r['site']==key],key=lambda r:(r['date'],r['panel'])):
            day=report['date']
            stamp=date.fromisoformat(day)
            pub=report['report_date']
            require(2026==stamp.year and stamp<date.fromisoformat(ISSUED),'collection date')
            require(not pub or stamp<=date.fromisoformat(pub)<date.fromisoformat(ISSUED),'report date')
            panel=report['panel']
            url=report['source_url']
            require(official(url) and url.endswith('.pdf') and '/wp-content/uploads/'in url,'lab URL')
            require(report['code'].isdigit() and len(report['code'])=={'q':6,'w':5,'m':7}[panel],key+' ID')
            expected=set(METHODS[panel])-{'turbidity'}
            require(expected==((set(report['values'])|set(report['excluded']))-{'turbidity'}),'column coverage')
            require(not report['excluded'] or report['excluded']==['nitrate_n'],'unexpected omission')
            excluded.update(report['excluded'])
            sample=dict(date=day,reported_date=pub,panel=PANELS[panel],sample_id=report['code'],
                  sampling_method='Random sampling' if panel=='q' else None,
                  source_url=url,source_page=1,index_url=evidence['panels'][report['index']],
                  results={},omitted={k:'Direction of the reporting limit is ambiguous in the extracted text.'
                                      for k in report['excluded']})
            for k,token in report['values'].items():
                require(re.fullmatch(r'[0-9]+(?:\.[0-9]+)?\*?',token),key+' number')
                require((day,k)not in seen,key+' same-day conflict')
                seen.add((day,k))
                marked=token.endswith('*')
                require(not marked or panel=='w','star outside water panel')
                bare=token.rstrip('*')
                val=Decimal(bare)
                require(val>=0 and (k!='ph'or val<=14),'invalid magnitude')
                require(k not in ('ammonium_n','kjeldahl_n','total_p','nitrate_n')or marked,'missing accreditation flag')
                item=dict(value=float(val),qualifier='=',display=bare,method=METHODS[panel][k],
                          outside_accreditation=True if marked else None)
                sample['results'][k]=item
                latest[k]=dict(**item,date=day,reported_date=pub,source_url=url,sample_id=report['code'])
                count[k]+=1
            values=sample['results']
            if 'bod5' in values:
                require(values['bod5']['value']<=values['cod']['value'],'review oxygen demand')
            if 'ammonium_n' in values:
                require(values['ammonium_n']['value']<=values['kjeldahl_n']['value'],'review nitrogen fractions')
            samples.append(sample)
        dates={s['date']for s in samples}
        product['reservoirs'].append(dict(**catalog,description=NOTES[key],
            status='verified_samples'if samples else'no_verified_samples',
            latest_date=max(dates,default=None),first_date=min(dates,default=None),
            sample_days=len(dates),report_count=len(samples),latest=latest,samples=samples,
            missing_metrics=sorted(set(metrics)-set(latest)),filtration=dict(status='not_reported',
            description='No filter operating measurements in these reports.',source_url=catalog['source_url'])))
    per_site=product['reservoirs']
    entries=[s for r in per_site for s in r['samples']]
    audit=dict(issued=ISSUED,reservoirs=len(per_site),reports=len(reports),values=sum(count.values()),
        reservoir_days=sum(r['sample_days']for r in per_site),unique_dates=len({s['date']for s in entries}),
        date_range=[min(s['date']for s in entries),max(s['date']for s in entries)],
        measurement_counts=count,omitted_uncertain_limit=excluded,
        explicitly_outside_accreditation=sum(x['outside_accreditation']is True for s in entries for x in s['results'].values()),
        missing_report_dates=sum(s['reported_date']is None for s in entries),
        reports_by_panel=Counter(s['panel']for s in entries),
        reservoir_count_by_metric={k:sum(k in r['latest']for r in per_site)for k in metrics},
        reservoir_summary={r['id']:dict(days=r['sample_days'],reports=r['report_count'],last=r['latest_date'],
                            fields=len(r['latest']))for r in per_site},
        evidence_sha256=hashlib.sha256(EVIDENCE.read_bytes()).hexdigest())
    return product,audit

def packed(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--verify',action='store_true')
    args=cli.parse_args()
    product,audit=build(json.loads(EVIDENCE.read_bytes()))
    body=packed(product)
    audit['product_sha256']=hashlib.sha256(body).hexdigest()
    if args.verify:
        require(body==PRODUCT.read_bytes(),'import mismatch')
        require(json.loads(AUDIT.read_bytes())==audit,'audit mismatch')
    else:
        for filename,blob in [(PRODUCT,body),(AUDIT,json.dumps(audit,indent=2,sort_keys=True).encode())]:
            temp=filename.with_suffix('.part')
            temp.write_bytes(blob)
            temp.replace(filename)
    print(json.dumps({k:v for k,v in audit.items()if k not in ('reservoir_summary',)},indent=1))
