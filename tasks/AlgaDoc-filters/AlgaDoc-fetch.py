"""Collect published Oregon drinking-water reports for two identified cartridge filtration systems."""
import argparse
from datetime import date, datetime, timezone
from pathlib import Path
import hashlib
import json
import re
import time

CACHE=Path.home()/'.cache/algadoc/parallel/AlgaDoc-filters'
PORTAL='https://yourwater.oregon.gov/'
SITES={'00304':('Alderwood Water Dev Co','Woahink Lake','lake'),
       '93461':('Breitenbush Hot Springs','Breitenbush River','river')}
LIMIT=140_000_000

def require(ok, label):
    if not ok:
        raise ValueError(label)

def sha(blob):
    return hashlib.sha256(blob).hexdigest()

def cached(name):
    return CACHE/('AlgaDoc-'+name)

def listings(site, cutoff):
    source=cached('surface'+site+'.html').read_text()
    inventory=cached('inventory'+site+'.html').read_text()
    name,water,kind=SITES[site]
    require(name.upper() in source.upper() and 'Date<br>Received' in source, 'report table changed')
    require(name.upper() in inventory.upper() and ('EP FOR '+water.upper()) in inventory.upper()
            and ('TP FOR '+water.upper()) in inventory.upper() and '>WTP-A<' in inventory
            and '>CARTRIDGE<' in inventory and 'FILTRATION, CARTRIDGE' in inventory, 'source or filtration changed')
    seen=set()
    for row in source.split('<tr'):
        link=re.search(r"href='(docs/op-swtr/"+site+r"-[aA]-(20[0-9]{4})\.pdf)'",row)
        if not link: continue
        path, period=link.groups()
        month=datetime.strptime(period,'%Y%m').date()
        if month<date(2023,1,1) or month>=cutoff.replace(day=1):continue
        tokens=re.findall(r'>([A-Za-z]{3} [0-9]{2}, [0-9]{4})(?: \(pdf\))?<',row)
        require(len(tokens)==2 and 'WTP-A' in row,'unexpected report metadata '+path)
        reported,received=[datetime.strptime(t,'%b %d, %Y').date() for t in tokens]
        require(reported==month and received>=reported,'wrong monitoring month '+path)
        if received>=cutoff:continue
        require(period not in seen,'duplicate filing '+path)
        seen.add(period)
        yield dict(site=site,period=period,received=str(received),url=PORTAL+path,
                   incomplete=('incomplete' in row.lower()),file=path.split('/')[-1])

def fetch(client,url,dest,refresh=False):
    if dest.is_file() and not refresh:return True
    require(sum(f.stat().st_size for f in CACHE.iterdir() if f.is_file())+2_000_000<=LIMIT,'cache limit')
    import requests
    try:
        with client.get(url,stream=True,timeout=(7,20),allow_redirects=False) as resp:
            # Some Oregon archives explicitly redirect WTP-A to lowercase WTP-a.
            if resp.status_code in (301,302,307,308) and url!=url.lower():
                require(resp.headers.get('Location')==url.lower(),'unexpected redirect')
                resp.close()
                return fetch(client,url.lower(),dest,refresh)
            if resp.status_code in (403,429):
                raise SystemExit('Stopped on refusal or rate limit')
            if resp.status_code!=200:
                print('missing',dest.name,resp.status_code,flush=True)
                return False
            data=bytearray()
            for chunk in resp.iter_content(8192):
                if len(data)+len(chunk)>2_000_000:
                    print('size limit',dest.name,flush=True)
                    return False
                data.extend(chunk)
            if dest.suffix=='.pdf':
                require(data.startswith(b'%PDF-') and b'%%EOF' in data[-1024:],'invalid publication')
            else: require(b'oregon.gov' in data and b'</html>' in data.lower(),'invalid index')
            temp=dest.with_suffix('.part')
            temp.write_bytes(data)
            temp.replace(dest)
            return True
    except requests.RequestException as exc:
        print('skipped',dest.name,type(exc).__name__,flush=True)
        return False
    finally:
        time.sleep(1)

if __name__=='__main__':
    import requests
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--refresh-index',action='store_true',help='update official publication and source lists')
    parser.add_argument('--refresh-pdf',action='store_true',help='also re-fetch monthly reports previously downloaded')
    parser.add_argument('--limit',type=int,default=100)
    args=parser.parse_args()
    cutoff=datetime.now(timezone.utc).date()
    CACHE.mkdir(parents=True,exist_ok=True)
    with requests.Session() as client:
        rows=[]
        for code in SITES:
            for page in ('surface','inventory'):
                require(fetch(client,PORTAL+page+'.php?pwsno='+code,cached(page+code+'.html'),
                              args.refresh_index),'publication index missing')
            rows.extend(listings(code,cutoff))
        rows.sort(key=lambda r:(-int(r['period']),r['site']))
        print('Listed monthly PDFs',len(rows),flush=True)
        done=0
        for j,row in enumerate(rows[:max(0,args.limit)]):
            done+=int(fetch(client,row['url'],cached(row['file']),args.refresh_pdf))
            if (j+1)%20==0:print('Processed',j+1,'available',done,flush=True)
        print('Available reports',done,flush=True)
