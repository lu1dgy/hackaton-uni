"""AlgaDoc. Inventory of public CLMS metadata only. No numerical observations."""
from collections import Counter
from pathlib import Path
from hashlib import sha256
from datetime import datetime, date
from urllib.parse import urlsplit
import io, csv, json, calendar, sys, runpy, re

ROOT = Path(__file__).resolve().parent
A = runpy.run_path(str(ROOT/'AlgaDoc-fetch.py'))
raw = A['raw']
audit = ROOT/'AlgaDoc-audit.json'
URL = 'https://land.copernicus.eu/en/data-policy'
DOI = {(300,2):'801137b8-9575-43ef-a073-140b663cc61c',(100,2):'deae3db1-a214-4375-8d1a-63c42498050e',
       (300,1):'b8e48c8d-f44e-40eb-9583-4a3254c2bbb3',(100,1):'e15ffbfd-644c-48e8-8c2c-5a14e0f523c1'}
def manifest():
    if audit.is_file():
        return json.loads(audit.read_bytes())['sources']
    return {r['key']:r for r in A['records']() if r.get('status')==200 and
            (r['key'].endswith(('-all.json','-all.txt','-nodes.json','-cog.txt','-nc.txt','.html'))
             or r['key'].startswith('c_gls_'))}

def read(key):
    data=raw(key).read_bytes()
    if sha256(data).hexdigest()!=sources[key]['sha256']:raise ValueError('Changed source '+key)
    return data

def assets(res,version,stac,x):
    name=x['Name']
    if name in stac:
        feature=stac[name]
        bands=feature['assets']
        props=feature['properties']
        assert x['Id'] in bands['Product']['href']
        assert props['start_datetime'][:10]==x['ContentDate']['Start'][:10]
        assert props['end_datetime'][:10]==x['ContentDate']['End'][:10]
        keys={k.removeprefix('lwq100_'):a for k,a in bands.items()}
        assert ('chlamean' in keys)==(version==2)
        for key in ('tmean','chlamean','qflag','nobs','fobs','lobs','chlaunc','tnobs'):
            if key not in keys: continue
            a=keys[key]
            assert 's3' in a['auth:refs'] and 'oidc' in a['alternate']['https']['auth:refs']
            yield key,'STAC',a['href'],a['alternate']['https']['href'],a['file:size']
    else:
        assert version==2
        p=f'CLMS-{res}-nodes.json' if '202612110000' in name else name+'.json'
        ns=json.loads(read(p))['result']
        for n in ns:
            m=re.search(r'-(TMEAN|CHLAMEAN|QFLAG|NOBS|FOBS|LOBS|CHLAUNC|TNOBS)_',n['Name'])
            if not m: continue
            assert not n['ChildrenNumber'] and n['Nodes']['uri'].endswith('/Nodes')
            yield m.group(1).lower(),'OData Nodes','s3:/'+x['S3Path']+'/'+n['Name'],n['Nodes']['uri'][:-6]+'/$value',n['ContentLength']

def assemble():
    products=[]
    layers=[]
    for res,ver in sorted(DOI):
        key=f'CLMS-{res}-'+('v1-' if ver==1 else '')+'all.txt'
        doi='https://doi.org/10.2909/'+DOI[res,ver]
        assert DOI[res,ver] in read(f'CLMS-{res}'+('-v1' if ver==1 else '')+'.html').decode()
        doc=json.loads(read(key))
        assert len(doc['value'])==doc['@odata.count'] and not doc.get('@odata.nextLink')
        dataset=f'lwq-nrt_global_{res}m_10daily_v{ver}'
        features=json.loads(read('clms_'+dataset+'_cog-all.json'))
        assert not any(i['rel']=='next' for i in features['links'])
        stac={f['id']:f for f in features['features']}
        assert len(stac)==len(features['features'])
        assert stac.keys()<={x['Name'] for x in doc['value']}
        for x in doc['value']:
            attr={v['Name']:v['Value']for v in x['Attributes']}
            assert attr['datasetIdentifier']==dataset and attr['temporalRepeatRate']=='10daily' and x['Online']
            first=x['ContentDate']['Start']
            last=x['ContentDate']['End']
            p=dict(dataset=dataset,resolution_m=res,sensor=attr['instrumentShortName'],version=attr['productVersion'],
                   period_start_utc=first,period_end_utc=last,published_utc=x['PublicationDate'],
                   modified_utc=x['ModificationDate'],format=attr['fileFormat'],product_id=x['Id'],
                   product_name=x['Name'],bytes=x['ContentLength'],s3='s3:/'+x['S3Path'],doi=doi,policy=URL)
            products.append(p)
            if p['format']!='cog':continue
            keys=set()
            for band,method,s3,https,size in assets(res,ver,stac,x):
                assert s3.startswith(p['s3']+'/') and x['Id'] in https and size>0 and band not in keys
                keys.add(band)
                layers.append(dict(product_id=x['Id'],band=band,verified_via=method,bytes=size,
                                   s3=s3,https_oidc=https))
            assert 'tmean' in keys and 'nobs'in keys
            if ver==2:assert {'qflag','chlamean'}<=keys
    products.sort(key=lambda x:(x['period_start_utc'],x['resolution_m'],x['version'],x['format']))
    layers.sort(key=lambda x:(x['product_id'],x['band']))
    return products,layers

def csv_content(rows):
    io1=io.StringIO(newline='')
    w=csv.DictWriter(io1,fieldnames=list(rows[0]),lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    return io1.getvalue().encode()

def build():
    products,layers=assemble()
    files={'AlgaDoc-products.csv':csv_content(products),'AlgaDoc-assets.csv':csv_content(layers)}
    denied=(json.loads(audit.read_bytes())['anonymous_access'] if audit.is_file() else
            [r for r in A['records']() if r['key'].startswith('CLMS-sample-')])
    assert len(denied)==4 and all(x['status']==401 and x['url'] in {a['https_oidc']for a in layers} for x in denied)
    stats={}
    for tag in sorted({x['dataset'] for x in products}):
        pp=[x for x in products if x['dataset']==tag]
        ss={x['period_start_utc']for x in pp}
        stats[tag]=dict(first=min(ss),last=max(x['period_end_utc']for x in pp),
                        dekads=len(ss),products=len(pp),by_year=Counter(t[:4]for t in ss),
                        doi=pp[0]['doi'])
    report=dict(snapshot='2026-12-28',kind='metadata_only',measured_rows=0,confirmed_lake_ids=[],
                attribution="Generated using European Union's Copernicus Land Monitoring Service information. AlgaDoc extracted and normalized catalogue metadata.",
                sources=sources,policy=URL,anonymous_access=denied,summary=stats,products=len(products),
                asset_counts=Counter(a['band']for a in layers),
                sha256={k:sha256(v).hexdigest()for k,v in files.items()})
    files[audit.name]=(json.dumps(report,ensure_ascii=False,indent=2,sort_keys=True)+'\n').encode()
    return files

def restore():
    for k,v in sources.items():
        u=v['url']
        assert urlsplit(u).hostname in ('land.copernicus.eu','catalogue.dataspace.copernicus.eu',
                                        'stac.dataspace.copernicus.eu','s3.waw3-1.cloudferro.com')
        assert '/$value' not in u and '/eodata/' not in u
        A['get'](k,u)
        read(k)

if __name__=='__main__':
    if not __debug__:raise RuntimeError('Run with assertions enabled')
    sources=manifest()
    if '--restore' in sys.argv:restore()
    for fn,content in build().items():
        path=ROOT/fn
        if '--write' in sys.argv:
            tmp=path.with_suffix('.tmp')
            tmp.write_bytes(content)
            tmp.replace(path)
        if path.read_bytes()!=content:raise ValueError('Release mismatch: '+fn)
        print(fn,len(content),sha256(content).hexdigest())
