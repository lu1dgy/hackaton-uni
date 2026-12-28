from pathlib import Path
import runpy,json,hashlib
R=Path(__file__).resolve().parent
F=runpy.run_path(str(R/'AlgaDoc-v3-fetch.py'))
get=F['get']
def request(k,u):
    try:return json.loads(get('v3-'+k+'.json',u,500000).read_bytes())
    except Exception as e:print(k,str(e)[:124],flush=True);return {}
if __name__=='__main__':
    for loc,i in [('bj',19222561),('ec',25095480)]:
        d=request(loc,'https://zenodo.org/api/records/'+str(i))
        print(loc,d.get('metadata',{}).get('access_right'),d.get('metadata',{}).get('license'),flush=True)
        for j,f in enumerate(d.get('files',[])):
            print(f['key'],f['size'],flush=True)
            if (d['metadata']['access_right']=='open' and d['metadata']['license']['id'] in ('cc-by-4.0','cc-zero','cc-by-3.0')
              and f['size']<4_000_000 and Path(f['key']).suffix.lower() in ('.csv','.txt','.xlsx','.zip','.xls','.tsv')):
                p=get('v3-'+loc+str(j)+Path(f['key']).suffix,f['links']['self'],4_000_000)
                assert 'md5:'+hashlib.md5(p.read_bytes()).hexdigest()==f['checksum']
    for loc,i in [('ng','8pk0p2p4h'),('ug','7h44j104w')]:
        d=request(loc,'https://datadryad.org/api/v2/datasets/doi%3A10.5061%2Fdryad.'+i)
        if d:
            print(loc,d.get('license'),d.get('storageSize'),flush=True)
            u=d.get('_links',{}).get('stash:files',{}).get('href')
            if u:
                p=request(loc+'-files','https://datadryad.org'+u)
                print([(v['path'],v['size'])for v in p['_embedded']['stash:files']],flush=True)
    for loc,i in [('dian',31829674),('taihu',29191337)]:
        d=request(loc,'https://api.figshare.com/v2/articles/'+str(i))
        if d:print(loc,d.get('license'),[(f['name'],f['size']) for f in d['files']][:6],flush=True)
