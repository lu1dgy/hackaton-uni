"""Verify AlgaDoc's compact public report extract offline using only the Python standard library."""
from collections import Counter
from datetime import date,timedelta
from decimal import Decimal
import gzip
import hashlib
import json
from pathlib import Path
import re

HERE=Path(__file__).resolve().parent
def require(valid,label):
    if not valid:raise ValueError(label)

def run():
    source=json.loads((HERE/'AlgaDoc-filters-sources.json').read_bytes())
    check=json.loads((HERE/'AlgaDoc-filters-audit.json').read_bytes())
    blob=(HERE/'AlgaDoc-filters.json.gz').read_bytes()
    require(hashlib.sha256(blob).hexdigest()==check['sha256'],'hash mismatch')
    data=json.loads(gzip.decompress(blob),parse_float=Decimal)
    cutoff=date.fromisoformat(check['issued'])
    require(data['metric']==13 and data['schema']=='AlgaDoc-filters/1' and data['issued']==str(cutoff),
            'wrong release')
    expected={'00304':('Woahink Lake','lake'),'93461':('Breitenbush River','river')}
    require(data['systems'].keys()==source.keys()==check['systems'].keys()==expected.keys(),'site IDs')
    total=maximum=recent=0
    latest=date.min
    for code,station in data['systems'].items():
        require((station['source_name'],station['source_type'])==expected[code]
                and station['hydrolakes'] is None and station['inventory_filter_type']=='cartridge',
                'source link')
        require(station['inventory']==source[code]['inventory'] and station['reports']==source[code]['index'],
                'source URLs')
        summary=check['systems'][code]
        by_month=Counter()
        records=station['rows']
        require(len(records)==summary['records']==summary['distinct_days'] and records[0][0]==summary['first']
                and records[-1][0]==summary['last'],'daily counts')
        prev=date(2022,12,31)
        for d,before,after,drop,daily,peak in records:
            current=date.fromisoformat(d)
            month=current.strftime('%Y%m')
            report=source[code]['filings'][month]
            require(prev<current<=date.fromisoformat(report['received'])<cutoff,'chronology')
            prev=current
            require(not report['incomplete'] and report['decision']=='retained'
                    and re.fullmatch('[0-9a-f]{64}',report['sha256'])
                    and report['url'].lower()=='https://yourwater.oregon.gov/docs/op-swtr/'+code+'-a-'+month+'.pdf',
                    'unverified report')
            require(before>=after>=0 and drop>=0 and abs(before-after-drop)<=Decimal('.02'),'pressure')
            require(daily>=0 and (peak is None or peak>=daily),'turbidity')
            total+=1
            recent+=current>=cutoff-timedelta(days=30)
            maximum+=peak is not None
            by_month[month]+=1
            latest=max(latest,current)
        require(by_month=={k:v['days']for k,v in source[code]['filings'].items()if v['decision']=='retained'},
                'bad monthly totals')
        require(Counter(r[0][:4]for r in records)==summary['per_year'],'year totals')
        require(len({r[3] for r in records})==summary['distinct_pressure_differences'],'distinct pressure values')
        require(sum(r[2]==0 for r in records)==station['zero_outlet_pressure_count']==summary['days_with_zero_after_psi'],
                'zero outlet pressure count')
        dates={date.fromisoformat(r[0]):tuple(r[1:])for r in records}
        sequences={}
        for start in dates:
            if (start+timedelta(days=13)).month!=start.month:continue
            block=tuple(dates.get(start+timedelta(days=i))for i in range(14))
            if None in block or len(set(block))<3:continue
            require(sequences.setdefault(block,start.strftime('%Y%m'))==start.strftime('%Y%m'),'repeated series')
        print(code,len(records),'verified dates',summary['first'],summary['last'])
    require((total,maximum,recent,str(latest),0)==(check['records'],check['records_with_maximum'],
            check['recent_site_days'],check['latest'],check['hydrolakes_matches']),'combined counts')
    print('PASS:',total,'dated site records,',recent,'in final 30 full days and no assigned HydroLAKES IDs.')
if __name__=='__main__':run()
