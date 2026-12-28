from pathlib import Path
import hashlib,json,runpy,sys
from urllib.parse import urlencode
F=runpy.run_path(str(Path(__file__).with_name('AlgaDoc-fetch.py')))
get,C=F['get'],F['C']
def china():
    data=json.loads(get('cn1.json','https://zenodo.org/api/records/12730086').read_bytes())
    assert data['metadata']['license']['id']=='cc-by-4.0'
    for ix,f in enumerate(data['files'][3:],3):
        p=get('cn'+str(ix)+Path(f['key']).suffix,f['links']['self'])
        assert 'md5:'+hashlib.md5(p.read_bytes()).hexdigest()==f['checksum']
        print(p.name,p.open('rb').read(140))
def syke():
    start="https://rajapinnat.ymparisto.fi/api/vesla/2.0/odata/Result_Wide?"
    cols='Site_Id,Site,Sampling_id,Time,SampleDepthUpper_m,SampleDepthLower_m,Sample_Id,Determination_Id,Flag,Value,Unit,Uncertainty,DeterminationCode,Site_Wide/CoordEUREFFIN_WGS84_Lat,Site_Wide/CoordEUREFFIN_WGS84_Long,Site_Wide/SiteRadius_m,Site_Wide/LakeCode'
    params={'$filter':"AnalyteCode eq 'CP' and Time ge datetimeoffset'2022-12-31T22:00:00Z' and Time lt datetimeoffset'2026-12-27T00:00:00Z' and Site_Wide/EnvironmentType eq 'Lake'",'$expand':'Site_Wide','$select':cols,'$orderby':'Sample_Id,Determination_Id'}
    u=start+urlencode(params)
    for ix in range(60):
        assert u.startswith(start)
        p=get('fi-chl-%03d.json'%ix,u)
        d=json.loads(p.read_bytes())
        print(ix,len(d['value']),d['value'][0] if ix==0 else '',flush=True)
        u=d.get('odata.nextLink')
        if not u:return
    raise ValueError('pagination cap')
if __name__=='__main__':
    for task in sys.argv[1:]:{'cn':china,'fi':syke}[task]()
def australia():
    import csv
    s=get('ausite.csv','https://www.data.act.gov.au/resource/kcii-s5em.csv?$select=distinct%20siteid,sitename,latitude,longitude')
    ids=sorted([r['siteid'] for r in csv.DictReader(s.open()) if any(x in r['sitename'] for x in ('Lake ',' Reservoir',' Pond'))])
    q={'$where':"date >= '2023-01-01T00:00:00' and variable in ('Temperature','Turbidity','Chlorophyll a') and siteid in ("+','.join("'"+i+"'" for i in ids)+")",'$limit':10000,'$order':'siteid,date,variable,depth'}
    p=get('auact.csv','https://www.data.act.gov.au/resource/kcii-s5em.csv?'+urlencode(q))
    rows=list(csv.DictReader(p.open()))
    assert len(rows)<10000
    print(len(rows),rows[0],rows[-1])
    g=runpy.run_path(str(Path(__file__).with_name('AlgaDoc-geo.py')))
    pts={(float(r['longitude']),float(r['latitude'])) for r in rows}
    key,fs=g['geometry'](pts,'au')
    shore=g['Shore'](fs)
    print([(x,shore.locate(x)) for x in sorted(pts)])
def secchi():
    start="https://rajapinnat.ymparisto.fi/api/vesla/2.0/odata/Sampling?"
    cols='Site_Id,Site,Sampling_id,Time,ParameterCode,Value,Unit,Site_Wide/CoordEUREFFIN_WGS84_Lat,Site_Wide/CoordEUREFFIN_WGS84_Long,Site_Wide/SiteRadius_m,Site_Wide/LakeCode'
    params={'$filter':"ParameterCode eq 'SDT' and Time ge datetimeoffset'2022-12-31T22:00:00Z' and Time lt datetimeoffset'2026-12-27T00:00:00Z' and Site_Wide/EnvironmentType eq 'Lake'",'$expand':'Site_Wide','$select':cols,'$orderby':'Sampling_id'}
    u=start+urlencode(params)
    for ix in range(60):
        assert u.startswith(start)
        p=get('fi-sdt-%03d.json'%ix,u)
        d=json.loads(p.read_bytes())
        print(ix,len(d['value']),d['value'][0] if ix==0 else '',flush=True)
        u=d.get('odata.nextLink')
        if not u:return
    raise ValueError('pagination cap')

def ancillary():
    import csv,gzip,zipfile
    root=Path(__file__).resolve().parent
    with zipfile.ZipFile(root.parents[1]/'modules/outlook/data/AlgaDoc-measurements.zip') as z:
        olci={n.split('/')[-1] for n in z.namelist() if n.startswith('olci/')}
    with gzip.open(root/'AlgaDoc-field.csv.gz','rt') as f:
        ids=sorted({int(r['station'].split(':')[1]) for r in csv.DictReader(f) if r['country']=='Finland' and r['hylak_id'] in olci})
    print(len(ids),flush=True)
    start="https://rajapinnat.ymparisto.fi/api/vesla/2.0/odata/Result_Wide?"
    for chunk in range(0,len(ids),12):
        spec=' or '.join('Site_Id eq '+str(i) for i in ids[chunk:chunk+12])
        params={'$filter':"("+spec+") and (AnalyteCode eq 'TURB' or AnalyteCode eq 'TEMP') and Time ge datetimeoffset'2022-12-31T22:00:00Z' and Time lt datetimeoffset'2026-12-27T00:00:00Z' and SampleDepthUpper_m le 2.0M and Site_Wide/EnvironmentType eq 'Lake'",
         '$select':'Site_Id,Site,Sampling_id,Time,SampleDepthUpper_m,SampleDepthLower_m,Sample_Id,Determination_Id,Flag,Value,Unit,Uncertainty,DeterminationCode,AnalyteCode',
         '$orderby':'Sample_Id,Determination_Id'}
        u=start+urlencode(params)
        for ix in range(15):
            assert u.startswith(start)
            name='fi-other-%03d-%02d.json'%(chunk,ix)
            d=json.loads(get(name,u).read_bytes())
            print(name,len(d['value']),flush=True)
            u=d.get('odata.nextLink')
            if not u:break
        else:raise ValueError('page cap')
