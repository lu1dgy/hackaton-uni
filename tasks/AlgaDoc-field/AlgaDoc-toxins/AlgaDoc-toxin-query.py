"""Request analytical records only. Restricted to public lake results from 2023 to the last completed day."""
from pathlib import Path
from urllib.parse import urlencode
import json,runpy,os,sys
R=Path(__file__).resolve().parent
A=runpy.run_path(str(R/'AlgaDoc-toxin-fetch.py'));get=A['get'];raw=A['raw']
base='https://rajapinnat.ymparisto.fi/api/vesla/2.0/odata/'
def fi():
    get('fi.json',base+'Determination?'+urlencode({'$filter':"substringof('microc',tolower(Analyte)) or substringof('cystin',tolower(Analyte)) or substringof('anatoxin',tolower(Analyte)) or substringof('cylindrosper',tolower(Analyte))"}))
    codes=sorted({r['AnalyteCode'] for r in json.loads(raw('fi.json').read_bytes())['value']})
    for part,group in enumerate((codes[:5],codes[5:])):
        filt="("+" or ".join("AnalyteCode eq '"+c+"'"for c in group)+") and Time ge datetimeoffset'2022-12-31T22:00:00Z' and Time lt datetimeoffset'2026-12-27T22:00:00Z' and Site_Wide/EnvironmentType eq 'Lake'"
        cols='Site_Id,Site,Sampling_id,Time,SampleDepthUpper_m,SampleDepthLower_m,Sample_Id,Determination_Id,Flag,Value,Unit,Uncertainty,DeterminationCode,AnalyteCode,Site_Wide/CoordEUREFFIN_WGS84_Lat,Site_Wide/CoordEUREFFIN_WGS84_Long,Site_Wide/SiteRadius_m,Site_Wide/LakeCode'
        q={'$expand':'Site_Wide','$filter':filt,'$select':cols,'$orderby':'Sample_Id,Determination_Id'}
        u=base+'Result_Wide?'+urlencode(q)
        for page in range(25):
            p=get('fi-'+str(part)+'-'+str(page)+'.json',u,2_000_000);d=json.loads(p.read_bytes())
            print(group,page,len(d['value']),flush=True)
            u=d.get('odata.nextLink')
            if not u:break
            assert u.startswith(base)
if __name__=='__main__':fi()
