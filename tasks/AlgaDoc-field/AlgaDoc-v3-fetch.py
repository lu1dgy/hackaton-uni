"""Serial V3 inputs. Strict caps and a reproducible subset of daytime profiles."""
from pathlib import Path
from urllib.parse import urlencode
import json,sys,runpy,hashlib,datetime as dt,os,math,csv,gzip,collections
R=Path(__file__).resolve().parent
F=runpy.run_path(str(R/'AlgaDoc-fetch.py'));C=F['C']
def path(k):return C/('AlgaDoc-'+k)
def get(key,url,cap=3_000_000):
    assert key.startswith('v3-')
    size=sum(x.stat().st_size for x in C.iterdir() if x.is_file())
    if size+cap>325_000_000:raise RuntimeError('budget')
    return F['get'](key,url,cap)
def earlier(key):return json.loads(path(key).read_bytes())
def targets():
    rows=earlier('swiss-file.json')
    # The Thetis profiler is attached to the fixed LéXPLORE platform.
    # Preserve measured time in UTC. No inference from a date-only station record.
    covered={2694617,2695347,2695349,2695351,2695541,2695543}
    result=[]
    for r in rows:
        t=r['mindatetime']
        if not t or t[:4]<'2023' or r['id']in covered:continue
        if not 7<=int(t[11:13])<=12:continue
        assert r['datasets_id']==809 and r['filetype']=='json'
        result.append(r)
    return sorted(result,key=lambda r:r['mindatetime'])
def swiss():
    n=0
    for r in targets():
        i=r['id']
        try:
            p=get('v3-ch-'+str(i)+'.csv','https://api.datalakes-eawag.ch/download/csv/'+str(i),180000)
            assert p.open('rb').read(10)==b'Time (UTC)'
            n+=1
        except Exception as e:print('skip',i,str(e)[:100],flush=True)
        if n and n%40==0:print(n,flush=True)
    print('received',n,flush=True)
def meta():
    for key,u in [
        ('malawi.json','https://data.mendeley.com/public-api/datasets/r4w8d94yhf/files?folder_id=root&version=1'),
        ('urug.json','https://data.mendeley.com/public-api/datasets/4fmh2gc5mj/files?folder_id=root&version=1'),
        ('titi.md','https://raw.githubusercontent.com/Andre031222/harmonized-titicaca-transparency/main/README.md'),
        ('titi-license.txt','https://raw.githubusercontent.com/Andre031222/harmonized-titicaca-transparency/main/LICENSE'),
        ('in.xlsx',earlier('v2-in.json')['files'][0]['links']['self'])]:
        try:p=get('v3-'+key,u);print(p.name,p.stat().st_size,flush=True)
        except Exception as e:print(str(e)[:125],flush=True)
def catalogue():
    days=sorted({r['mindatetime'][:10]for r in targets()})
    for year in sorted({d[:4]for d in days}):
        dates=[d for d in days if d.startswith(year)]
        params={'collections':'sentinel-3-olci-wfr-l2-netcdf','bbox':'6.6606,46.5001,6.6611,46.5004','datetime':dates[0]+'T00:00:00Z/'+dates[-1]+'T23:59:59Z','limit':300,'fields':'id,geometry,properties.datetime,properties.eo:cloud_cover,properties.s3:processing_timeliness'}
        url='https://planetarycomputer.microsoft.com/api/stac/v1/search?'+urlencode(params)
        for page in range(6):
            key='v3-scenes-'+year+'-'+str(page)+'.json'
            p=get(key,url,4000000)
            d=json.loads(p.read_bytes())
            print(key,len(d['features']),p.stat().st_size,flush=True)
            nxt=next((x['href'] for x in d['links'] if x.get('rel')=='next'),None)
            if not nxt:break
            assert nxt.startswith('https://planetarycomputer.microsoft.com/api/stac/')
            url=nxt
if __name__=='__main__':
    for option in sys.argv[1:]:
        try:{'meta':meta,'catalogue':catalogue,'swiss':swiss}[option]()
        except Exception as e:print(type(e),str(e)[:180],flush=True)
