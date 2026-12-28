"""Supplemental small, parameter-oriented requests, serialized using the project lock."""
from pathlib import Path
from urllib.parse import urlencode
import json,sys,runpy,hashlib,datetime as dt,os,csv,gzip,collections
R=Path(__file__).resolve().parent
F=runpy.run_path(str(R/'AlgaDoc-v3-fetch.py'))
get=F['get']
def discover():
    for code,topic in [('LA','(Brazil OR Brasil OR Paraguay OR Argentina OR Colombia OR Bolivia OR Chile OR Ecuador OR Peru OR Uruguay OR "South America")'),
                      ('AF','(Africa OR Malawi OR Kenya OR Ethiopia OR Uganda OR Egypt OR Congo OR Tanzania OR Nigeria OR Ghana OR Morocco OR Rwanda)'),
                      ('AP','(Australia OR "New Zealand" OR Japan OR India OR Thailand OR Indonesia OR Philippines OR China OR Taiwan OR Pakistan OR Korea)'),
                      ('field','("in situ" OR "in-situ" OR sampling OR "field measurements") AND (Europe OR Baltic OR Asia OR "remote sensing")')]:
        q={'query':'(chlorophyll OR chlorophyll-a OR clorofila OR "Secchi") AND (lake OR reservoir OR lago OR represa OR lagoon) AND '+topic+' AND publicationYear:[2024 TO 2026]','resource-type-id':'dataset','page[size]':200,'fields[dois]':'titles,publicationYear,rightsList,descriptions'}
        try:
            data=json.loads(get('v3-dc-'+code+'.json','https://api.datacite.org/dois?'+urlencode(q),4_000_000).read_bytes())
            print(code,data['meta']['total'],flush=True)
            for record in data['data']:
                t=record['attributes']['titles'][0]['title'];text=' '.join(v['description']for v in record['attributes'].get('descriptions',[]))
                if any(w in t.lower()for w in ['ocean','occurrence','marine','sediment','sea ice','metageno','holocene','snow','phytoplankton community','bloom forecast','gridded']):continue
                if '10.5281/zenodo.'in record['id'] and record['attributes'].get('rightsList')==[]:continue
                print(record['id'],t[:108], 'late' if any(y in text for y in ('2023','2024','2025','2026'))else '',flush=True)
        except Exception as e:print(str(e)[:160],flush=True)
def geometry():
    G=runpy.run_path(str(R/'AlgaDoc-geo.py'))
    xy=[(73.772,18.439)]
    k,u=G['geometry_key'](xy,'v3in')
    p=F['F']['get'](k,u,4_000_000)
    print(k,G['Shore'](json.loads(p.read_bytes())['features']).locate(xy[0],25),flush=True)
def finnish():
    # Fetch turbidity results, no temperature profiles, for events with known sample coordinates.
    ev=F['earlier']('v2-fi-ev-00.json')['value']
    station_ids=sorted(set(x['Paikka_Id']for x in ev))
    fields='Site_Id,Site,Sampling_id,Time,SampleDepthUpper_m,SampleDepthLower_m,Sample_Id,Determination_Id,Flag,Value,Unit,Uncertainty,DeterminationCode,AnalyteCode'
    for i in range(0,len(station_ids),10):
        where=' or '.join('Site_Id eq '+str(s) for s in station_ids[i:i+10])
        q={'$filter':"AnalyteCode eq 'TURB' and Time ge datetimeoffset'2022-12-31T22:00:00Z' and Time lt datetimeoffset'2026-12-27T00:00:00Z' and ("+where+")",'$select':fields,'$orderby':'Sample_Id,Determination_Id'}
        url='https://rajapinnat.ymparisto.fi/api/vesla/2.0/odata/Result_Wide?'+urlencode(q)
        for page in range(10):
            p=get('v3-fi-turb-%03d-%02d.json'%(i,page),url)
            d=json.loads(p.read_bytes());url=d.get('odata.nextLink')
            print(i,page,len(d['value']),flush=True)
            if not url:break
if __name__=='__main__':
    for cmd in sys.argv[1:]:
        try:{'geo':geometry,'dc':discover,'fi':finnish}[cmd]()
        except Exception as e:print('failed',cmd,repr(e)[:150],flush=True)
