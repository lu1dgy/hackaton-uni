"""Site-filtered public VESLA chemistry queries for reservoir monitoring sites."""
from pathlib import Path
from urllib.parse import urlencode
import runpy,json
A=runpy.run_path(str(Path(__file__).with_name('AlgaDoc-input.py')))
get,raw=A['get'],A['raw']
BASE='https://rajapinnat.ymparisto.fi/api/vesla/2.0/odata/'
CODES=('PO4P','PTOT','NTOT','NO2N','NO3N','COND','PH','NH4N','NO23N','O2D','O2S')
STATIONS=(65298,27187,4932,51862,53340,4619,30122,27241,26844,5129,27197)
def request():
    cols='Site_Id,Site,Sampling_id,Time,SampleDepthUpper_m,SampleDepthLower_m,Sample_Id,Determination_Id,Flag,Value,Unit,Uncertainty,DeterminationCode,AnalyteCode,Site_Wide/CoordEUREFFIN_WGS84_Lat,Site_Wide/CoordEUREFFIN_WGS84_Long,Site_Wide/SiteRadius_m,Site_Wide/LakeCode'
    c="("+" or ".join("AnalyteCode eq '"+s+"'"for s in CODES)+")"
    requests=[('met',BASE+'Determination?'+urlencode({'$filter':c}))]
    for j in range(0,len(STATIONS),4):
        p="("+" or ".join("Site_Id eq "+str(s)for s in STATIONS[j:j+4])+")"
        q={'$filter':c+' and '+p+" and Time ge datetimeoffset'2022-12-31T22:00:00Z' and Time lt datetimeoffset'2026-12-27T22:00:00Z'",'$expand':'Site_Wide','$select':cols,'$orderby':'Sample_Id,Determination_Id'}
        requests.append((f'obs{j}-',BASE+'Result_Wide?'+urlencode(q)))
    for kind,u in requests:
        for page in range(9):
            assert u.startswith(BASE)
            d=json.loads(get('fi-'+kind+str(page)+'.json',u,1_600_000).read_bytes())
            print(kind,page,len(d['value']),flush=True)
            u=d.get('odata.nextLink')
            if not u:break
        assert not u
if __name__=='__main__':request()
