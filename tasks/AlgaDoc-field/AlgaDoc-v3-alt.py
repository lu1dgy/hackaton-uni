from pathlib import Path
import runpy,json
R=Path(__file__).resolve().parent
f=runpy.run_path(str(R/'AlgaDoc-v3-fetch.py'))
get=f['get']
def task(k,u,cap=2_000_000):
    try:
        p=get('v3-'+k,u,cap)
        print(k,p.stat().st_size,p.open('rb').read(50),flush=True)
    except Exception as e:print(k,str(e)[:100],flush=True)
if __name__=='__main__':
    for loc in ('ng','ug'):
        obj=f['earlier']('v3-'+loc+'.json')
        task(loc+'-files.json','https://datadryad.org'+obj['_links']['stash:version']['href']+'/files')
    task('ec.pdf',f['earlier']('v3-ec.json')['files'][0]['links']['self'])
    for i,v in enumerate(('ec41477f-36e2-3638-8578-50aa9f76dbe7','b932bcb9-1705-379e-9f47-0c0af9cbaba9')):
        task('dc-se%d.json'%i,'https://api.datacite.org/dois/10.23729/fd-'+v)
