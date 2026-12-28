"""Offline extraction of dated cartridge/bag filtration operational reports from Oregon Health Authority."""
import argparse
import calendar
from collections import Counter,defaultdict
from datetime import date,datetime,timezone,timedelta
from decimal import Decimal
from pathlib import Path
import gzip
import json
import logging
import re
import runpy

HERE=Path(__file__).resolve().parent
F=runpy.run_path(str(HERE/'AlgaDoc-fetch.py'))
SITES,PORTAL,listings,cached,sha,require=(F[k]for k in ('SITES','PORTAL','listings','cached','sha','require'))
IMPORT=HERE/'AlgaDoc-filters.json.gz'
AUDIT=HERE/'AlgaDoc-filters-audit.json'
MANIFEST=HERE/'AlgaDoc-filters-sources.json'
TERMS='https://www.oregon.gov/pages/terms-and-conditions.aspx/'
GUIDE='https://www.oregon.gov/oha/ph/healthyenvironments/drinkingwater/operations/treatment/pages/turbidity.aspx'
CREDIT='Oregon Health Authority, Drinking Water Services. Surface Water Treatment Rule filings by Alderwood Water Dev Co and Breitenbush Hot Springs.'
COLUMNS=['date','before_psi','after_psi','differential_psid','daily_turbidity_ntu','daily_max_turbidity_ntu']
HEADERS=['day','psibeforefilter','psiafterfilter','psid','psidwhentochangefilter',
         'dailyturbidityreadingntu','highestreadingofthedayntu']

def pack(obj):
    return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()

def norm(value):
    return re.sub(r'[^a-z]','',(value or '').lower())

def validate_identity(text,record):
    site=record['site']
    beginning=text[:550]
    require('cartridgeorbagfiltration' in norm(beginning),'different_report')
    require(norm(SITES[site][0]) in norm(beginning),'system_name')
    require(re.search(r'41[\s-]*'+site+r'\b',beginning),'system_id')
    m=datetime.strptime(record['period'],'%Y%m')
    month=calendar.month_name[m.month]
    label=rf'\b(?:{month}|{month[:3]})[\s/-]+(?:{m.year}|{str(m.year)[-2:]})\b'
    # Alderwood sometimes prints the Month/Year field as YY-Mon (24-Dec, 25-Jan).
    reversed_label=rf'Month/Year:\s*{str(m.year)[-2:]}-{month[:3]}\b'
    require(re.search(label,beginning,re.I) or
            (site=='00304' and re.search(reversed_label,beginning,re.I)),'report_month')

def qty(value):
    if not value:return None
    require(re.fullmatch(r'[0-9]{1,5}(?:\.[0-9]{1,6})?',value),'non_numeric')
    return Decimal(value)

def quarantine_repeats(rows,filings):
    """No ground truth about which copy came first. Remove both sides of long repeated blocks."""
    windows=defaultdict(list)
    rows=sorted(rows)
    for pos in range(len(rows)-13):
        part=rows[pos:pos+14]
        start=date.fromisoformat(part[0][0])
        end=date.fromisoformat(part[-1][0])
        if (start.year,start.month)!=(end.year,end.month) or (end-start).days!=13:continue
        key=tuple(tuple(row[1:])for row in part)
        if len(set(key))>=3:windows[key].append(part)
    rejected=set()
    for matches in windows.values():
        if len({p[0][0][:7]for p in matches})>1:
            for p in matches:rejected.update(row[0]for row in p)
    for stamp in sorted(rejected):
        filing=filings[stamp[:7].replace('-','')]
        filing.setdefault('repeat_quarantine',[]).append(stamp)
        filing['days']-=1
        if not filing['days']:filing['decision']='repeated_sequences'
    return [row for row in rows if row[0] not in rejected],len(rejected)

def extract(record):
    import pdfplumber
    from pypdf import PdfReader
    source=cached(record['file'])
    with pdfplumber.open(source,pages=[1])as pdf:
        page=pdf.pages[0]
        text=page.extract_text()
        require(text,'no_text_layer')
        validate_identity(text,record)
        tables=page.extract_tables()
        require(tables,'no_table')
        headers=[]
        for tab in tables:
            for n,header in enumerate(tab):
                labels=[norm(c)for c in header if norm(c)]
                columns=[i for i,c in enumerate(header)if norm(c)]
                if labels==HEADERS:
                    headers.append((tab[n+1:],columns))
                elif labels==HEADERS[:-1]+['highestreading','ofthedayntu']:
                    # In older forms the heading spans two cells above one merged value column.
                    headers.append((tab[n+1:],columns[:7]))
        require(len(headers)==1,'unknown_table_layout')
        data,cols=headers[0]
    # A second engine must agree on the same day and all numeric fields, including blank positions
    # identified from the visual table grid in the first pass.
    raw_page=PdfReader(source).pages[0]
    # A few PDFs contain a malformed near-zero drawing coordinate (path m/l operators).
    # Keep this fact in the manifest. Do not suppress other PDF or cell parsing issues.
    malformed=b'0.00000000000-22737368'
    graphics=raw_page.get_contents().get_data()
    if malformed in graphics and re.search(re.escape(malformed)+rb'\s+[ml]\b',graphics):
        record['drawing_coordinate_warning']=True
    def drawing_warning(rec):
        return not (record.get('drawing_coordinate_warning') and malformed.decode() in rec.getMessage())
    log=logging.getLogger('pypdf.generic._base')
    log.addFilter(drawing_warning)
    try:
        independent=raw_page.extract_text(extraction_mode='layout')
    finally:
        log.removeFilter(drawing_warning)
    other=defaultdict(list)
    for s in independent.splitlines():
        words=s.split()
        # OHA's numbered footnote below the table also begins with "1".
        if (len(words)>=5 and re.fullmatch(r'[0-9]{1,2}',words[0])
                and all(re.fullmatch(r'[0-9]+(?:\.[0-9]+)?',x) for x in words[1:])):
            other[words[0]].append(words)
    start=datetime.strptime(record['period'],'%Y%m').date()
    last=calendar.monthrange(start.year,start.month)[1]
    rejects=Counter()
    rows=[]
    seen=set()
    for cells in data:
        if len(cells)<=max(cols):continue
        fields=[(cells[j] or '').strip() for j in cols]
        if not fields[0].isdigit():continue
        day=int(fields[0])
        require(day not in seen,'duplicate_day')
        seen.add(day)
        if not 1<=day<=last:
            if any(fields[j] for j in [1,2,3,5,6]): rejects['outside_month']+=1
            continue
        if not any(fields[j] for j in [1,2,3,5,6]):
            rejects['no_readings']+=1
            continue
        try:
            before,after,drop,ntu,highest=map(qty,[fields[j] for j in (1,2,3,5,6)])
        except ValueError:
            rejects['non_numeric']+=1
            continue
        if None in (before,after,drop):
            rejects['missing_pressure_pair']+=1
            continue
        if abs(before-after-drop)>Decimal('0.02') or before<after:
            rejects['pressure_mismatch']+=1
            continue
        if ntu is None:
            rejects['missing_daily_turbidity']+=1
            continue
        if other[fields[0]]!=[[v for v in fields if v]]:
            rejects['pdf_engines_disagree']+=1
            continue
        if highest is not None and highest<ntu:
            rejects['daily_max_below_daily']+=1
            continue
        rows.append([str(start.replace(day=day)),float(before),float(after),float(drop),
                     float(ntu),None if highest is None else float(highest)])
    require(len(seen)>=last-3,'incomplete_table')
    rejects['absent_day_rows']=len(set(range(1,last+1))-seen)
    return rows,dict(rejects)

def build(cutoff,selection=None):
    packaged={}
    summary={}
    sources={}
    for site,(system,water,source_type) in SITES.items():
        index=PORTAL+'surface.php?pwsno='+site
        inventory=PORTAL+'inventory.php?pwsno='+site
        filings={}
        rows=[]
        excluded=Counter()
        for entry in listings(site,cutoff):
            period=entry['period']
            if selection is not None and period not in selection[site]['filings']:continue
            path=cached(entry['file'])
            details=dict(url=entry['url'],received=entry['received'],incomplete=entry['incomplete'])
            filings[period]=details
            if not path.is_file():
                details['decision']='not_cached'
                continue
            details['sha256']=sha(path.read_bytes())
            if entry['incomplete']:
                details['decision']='marked_incomplete'
                continue
            try:
                measures,rejected=extract(entry)
            except ValueError as e:
                details['decision']=str(e)[:48]
                continue
            if entry.get('drawing_coordinate_warning'):
                details['drawing_coordinate_warning']=True
            details.update(decision='retained' if measures else 'no_verified_rows',days=len(measures),
                           rejected_days=rejected)
            rows.extend(measures)
            excluded.update(rejected)
        rows,excluded['repeated_sequences']=quarantine_repeats(rows,filings)
        require(rows,'No verified rows for '+site)
        rows.sort()
        unique=set(r[0] for r in rows)
        require(len(unique)==len(rows) and rows[-1][0]<str(cutoff),'invalid chronology')
        sources[site]=dict(index=index,inventory=inventory,filings=filings)
        packaged[site]=dict(name=system,source_name=water,source_type=source_type,hydrolakes=None,
                            country='USA',state='Oregon',site='WTP-A',inventory=inventory,reports=index,
                            inventory_filter_type='cartridge',historical_form='cartridge_or_bag',
                            zero_outlet_pressure_count=sum(r[2]==0 for r in rows),rows=rows)
        months={str(y)+str(m).zfill(2) for y in range(2023,cutoff.year+1)for m in range(1,13)
                if date(y,m,1)<cutoff.replace(day=1)}
        summary[site]=dict(system=system,water_source=water,records=len(rows),distinct_days=len(unique),
            report_months=len(filings),unlisted_months=sorted(months-set(filings)),
            decisions=Counter(r['decision']for r in filings.values()),excluded_days=excluded,
            first=rows[0][0],last=rows[-1][0],per_year=Counter(r[0][:4]for r in rows),
            days_with_daily_max=sum(r[-1]is not None for r in rows),
            days_with_zero_after_psi=sum(r[2]==0 for r in rows),
            distinct_pressure_differences=len({r[3]for r in rows}),
            distinct_pressure_triples=len({tuple(r[1:4])for r in rows}),
            commonest_pressure_triple_days=max(Counter(tuple(r[1:4])for r in rows).values()),
            maximum_gap_days=max(((date.fromisoformat(b[0])-date.fromisoformat(a[0])).days-1
                                    for a,b in zip(rows,rows[1:])),default=0))
    source_license='Publicly posted regulatory reports. No explicit open reuse license identified. Numeric facts only.'
    payload=dict(schema='AlgaDoc-filters/1',metric=13,issued=str(cutoff),credit=CREDIT,
                 source_terms=TERMS,rights=source_license,turbidity_reference=GUIDE,
                 time_precision='calendar day as reported, no timestamp or timezone supplied',
                 scope='Historical plant-level filtration records. Automated collection and individual filter ID unknown.',
                 quality='Repeated 14-day blocks with at least three distinct tuples removed across months. Zero outlet pressure is as reported, not independently validated.',
                 availability='Agency receipt dates are not guaranteed dates of initial public availability.',
                 columns=COLUMNS,systems=packaged)
    audit=dict(issued=str(cutoff),systems=summary,hydrolakes_matches=0,
               records=sum(a['records']for a in summary.values()),
               latest=max(a['last']for a in summary.values()),
               recent_site_days=sum(r[0]>=str(cutoff-timedelta(days=30))
                                    for s in packaged.values() for r in s['rows']),
               records_with_maximum=sum(a['days_with_daily_max']for a in summary.values()),
               tolerance_psid=.02,credit=CREDIT,terms=TERMS,rights=source_license)
    return payload,sources,audit

def put(dest,blob):
    temp=dest.with_suffix('.part')
    temp.write_bytes(blob)
    temp.replace(dest)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify',action='store_true')
    opt=parser.parse_args()
    if opt.verify:
        old_audit=json.loads(AUDIT.read_bytes())
        old_sources=json.loads(MANIFEST.read_bytes())
        payload,sources,audit=build(date.fromisoformat(old_audit['issued']),old_sources)
        blob=IMPORT.read_bytes()
        require(pack(payload)==gzip.decompress(blob),'import differs from PDF extraction')
        require(pack(sources)==pack(old_sources),'provenance differs from original data')
        audit['sha256']=sha(blob)
        require(pack(old_audit)==pack(audit),'audit differs')
        print('Verified published monthly forms, both PDF readers and all daily pressure differences.')
    else:
        payload,sources,audit=build(datetime.now(timezone.utc).date())
        blob=gzip.compress(pack(payload),mtime=0)
        audit['sha256']=sha(blob)
        put(IMPORT,blob)
        put(MANIFEST,json.dumps(sources,indent=2,sort_keys=True).encode())
        put(AUDIT,json.dumps(audit,indent=2,sort_keys=True).encode())
        print(json.dumps(audit,indent=2))
if __name__=='__main__':
    main()
