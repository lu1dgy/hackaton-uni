"""Public US Water Quality Portal lake observations. Keep methods and qualifiers distinct."""
import csv,json,requests,io,time,zipfile,gzip,os
from pathlib import Path
from collections import Counter
from .sources import CACHE,DATA

WQP='https://www.waterqualitydata.us/data/'
FIELDS=['OrganizationIdentifier','ActivityIdentifier','MonitoringLocationIdentifier','ActivityStartDate','ActivityStartTime/Time','ActivityStartTime/TimeZoneCode','ActivityDepthHeightMeasure/MeasureValue','ActivityDepthHeightMeasure/MeasureUnitCode','CharacteristicName','ResultSampleFractionText','ResultMeasureValue','ResultMeasure/MeasureUnitCode','ResultStatusIdentifier','MeasureQualifierCode','ResultDetectionConditionText','ResultValueTypeName','ResultAnalyticalMethod/MethodIdentifier','USGSPCode']
VARIABLES={'turbidity':'Turbidity','chlorophyll':'Chlorophyll a','secchi':'Depth, Secchi disk depth','temperature':'Temperature, water'}
def retrieve(name,query):
    p=CACHE/'wqp'/(name+'.zip')
    p.parent.mkdir(exist_ok=True,parents=True)
    if not p.exists():
        endpoint='Station' if name.startswith('locations') else 'Result'
        q=dict(siteType='Lake, Reservoir, Impoundment',countrycode='US',mimeType='csv',zip='yes',**{'startDateLo':'01-01-2023',**query})
        with requests.get(WQP+endpoint+'/search',params=q,stream=True,timeout=(12,210)) as response:
            print(name,response.status_code,response.headers.get('Total-Result-Count'))
            response.raise_for_status()
            with p.with_suffix('.part').open('wb') as o:
                for chunk in response.iter_content(1<<18):
                    o.write(chunk)
                    if o.tell()>250_000_000:raise ValueError('Partition query')
        if not zipfile.is_zipfile(p.with_suffix('.part')):raise ValueError('No CSV archive')
        p.with_suffix('.part').replace(p)
        time.sleep(3)
    with zipfile.ZipFile(p) as z,io.TextIOWrapper(z.open(z.namelist()[0]),encoding='utf-8-sig',errors='replace')as t:
        yield from csv.DictReader(t)
def quarter_temperature():
    import datetime,calendar
    today=datetime.datetime.now(datetime.timezone.utc).date()
    for y in range(2023,today.year+1):
        for m in range(1,13,3):
            a=datetime.date(y,m,1)
            if a>today:return
            b=min(today,datetime.date(y,m+2,calendar.monthrange(y,m+2)[1]))
            q=dict(characteristicName=VARIABLES['temperature'],startDateLo=a.strftime('%m-%d-%Y'),startDateHi=b.strftime('%m-%d-%Y'))
            key='temp-'+str(a)+'_'+str(b)
            for attempt in range(4):
                try:
                    # Complete and verify the response before reading any result.
                    it=retrieve(key,q)
                    first=next(it,None)
                    break
                except (requests.RequestException,ValueError,zipfile.BadZipFile):
                    if attempt==3:raise
                    time.sleep(45)
            if first:yield first
            yield from it

def pull(only=None):
    for k,v in [('locations',None),*VARIABLES.items()]:
        try:
            if only and k!=only:continue
            data=quarter_temperature() if k=="temperature" else retrieve(k,dict(characteristicName=v) if v else {})
            fields=FIELDS if v else ['MonitoringLocationIdentifier','MonitoringLocationName','MonitoringLocationTypeName','LatitudeMeasure','LongitudeMeasure','HorizontalCoordinateReferenceSystemDatumName']
            units=Counter()
            n=0
            tmp=CACHE/'wqp'/f'{k}.new.gz'
            tmp.parent.mkdir(exist_ok=True,parents=True)
            with gzip.open(tmp,'wt',encoding='utf-8') as f:
                w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore')
                w.writeheader()
                for row in data:
                    w.writerow(row)
                    units[row.get('ResultMeasure/MeasureUnitCode')]+=1
                    n+=1
            tmp.replace(CACHE/'wqp'/f'{k}.csv.gz')
            print(k,n,units.most_common(6))
        except Exception as e:print(k,type(e).__name__)
if __name__=='__main__':pull()
