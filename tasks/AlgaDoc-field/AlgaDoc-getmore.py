from pathlib import Path
import runpy,os,csv,json,zipfile,hashlib
a=runpy.run_path('AlgaDoc-rings.py')
get=a['F']['get'];raw=a['raw']
def fetch():
    data=raw('v2-br.tab').read_text().split('*/\n')[1];rows=[x for x in list(csv.reader(data.splitlines(),delimiter='\t'))[1:] if x[5][:4]=='2023']
    k,d=a['G']['geometry']([(float(r[3]),float(r[2]))for r in rows],'v2br')
    print(k,[p['attributes']for p in d],flush=True)
    desc=json.loads(raw('v2-tana.json').read_bytes())['files'][0]
    b=get('v2-tana.zip',desc['links']['self']).read_bytes();assert 'md5:'+hashlib.md5(b).hexdigest()==desc['checksum']
    get('v2-in.json','https://zenodo.org/api/records/10901935')
    for code in ('4fmh2gc5mj','4zc7f9mv58','r4w8d94yhf'):
        for name,url in [('dc','https://api.datacite.org/dois/10.17632/'+code+'.1'),('md','https://data.mendeley.com/public-api/datasets/'+code+'?version=1')]:
            try:p=get('v2-'+name+'-'+code+'.json',url);print(p.name,p.stat().st_size,flush=True)
            except Exception as exc:print(str(exc)[:160],flush=True)
    for scene in ('S3A_OL_2_WFR_20230909T094655_20230909T094955_0179_103_136_2160','S3B_OL_2_WFR_20250716T101713_20250716T102013_0180_109_008_1800'):
        get('v2-item-'+scene+'.json','https://planetarycomputer.microsoft.com/api/stac/v1/collections/sentinel-3-olci-wfr-l2-netcdf/items/'+scene)
if __name__=='__main__':fetch()
