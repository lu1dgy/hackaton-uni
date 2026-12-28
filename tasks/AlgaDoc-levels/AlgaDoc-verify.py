"""Independent standard-library checks of the package. --raw also checks local GWM and HydroLAKES caches."""
import argparse
from collections import Counter
import csv
from datetime import date, timedelta
import gzip
import hashlib
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]/'modules/outlook/data'
CACHE = Path.home()/'.cache/algadoc/parallel/AlgaDoc-levels'
SHORE = CACHE.parents[1]/'research/shore'

def require(ok, label):
    if not ok:
        raise ValueError(label)

def sha(blob):
    return hashlib.sha256(blob).hexdigest()

def check_raw(series, descriptor, hid):
    body = (CACHE/('AlgaDoc-'+series['url'].rsplit('/',1)[1])).read_bytes()
    require(sha(body)==series['sha256']==descriptor['sha256'], 'source hash')
    lines=body.decode('latin1').splitlines()
    require(lines[0].split()[0]==series['version'] and lines[1].split()[0]==series['target']
            and int(lines[4].split()[0])==series['pass_no'], 'target/pass')
    lat,lon=map(float,lines[2].split()[:2])
    if lon>180: lon-=360
    require((lat,lon)==(series['lat'],series['lon']), 'source coordinates')
    source=set()
    for line in lines:
        tokens=line.split()
        if len(tokens)!=16 or tokens[0]!=series['mission'] or tokens[13]!='0':
            continue
        if tokens[2]=='99999999' or 'U/A' in tokens or 'N/A' in tokens:
            continue
        source.add((tokens[2],int(tokens[3]),int(tokens[4]),int(tokens[1]),
                    float(tokens[14]),float(tokens[5]),float(tokens[6]),int(tokens[15])))
    for d,hm,cycle,h,r,e,p in series['rows']:
        hour,minute=map(int,hm.split(':'))
        require((d.replace('-',''),hour,minute,cycle,h,r,e,p) in source,'raw observation '+d)
    geom_file=SHORE/descriptor['geometry_file']
    if not geom_file.is_file():
        geom_file=CACHE/'shore'/descriptor['geometry_file']
    geom=json.loads(gzip.decompress(geom_file.read_bytes()))
    rings,=[f['geometry']['rings'] for f in geom['features'] if str(f['attributes']['Hylak_id'])==hid]
    require(sha(json.dumps(rings,separators=(',',':')).encode())==descriptor['geometry_sha256'],'rings hash')
    # Independent even/odd ray test across all rings, with a local metric shore test.
    count=0
    nearest=math.inf
    scale=111320*math.cos(math.radians(lat))
    for ring in rings:
        require(ring[0]==ring[-1],'open ring')
        for (x,y),(u,v) in zip(ring,ring[1:]):
            if (y>lat)!=(v>lat) and x+(u-x)*(lat-y)/(v-y)>lon:
                count+=1
            a,b=(x-lon)*scale,(y-lat)*110570
            dx,dy=(u-x)*scale,(v-y)*110570
            t=min(1,max(0,-(a*dx+b*dy)/(dx*dx+dy*dy or 1)))
            nearest=min(nearest,math.hypot(a+dx*t,b+dy*t))
    require(count%2 and nearest>=500,'shoreline check '+hid)

def main(raw):
    blob=(HERE/'AlgaDoc-levels.json.gz').read_bytes()
    data=json.loads(gzip.decompress(blob))
    audit=json.loads((HERE/'AlgaDoc-levels-audit.json').read_bytes())
    sources=json.loads((HERE/'AlgaDoc-levels-sources.json').read_bytes())
    require(audit['sha256']==sha(blob) and data['schema']=='AlgaDoc-levels/1' and data['datum']=='EGM2008'
            and data['unit']=='m' and data['metric']==9,'package identity')
    cutoff=date.fromisoformat(data['cutoff_exclusive'])
    require(str(cutoff)==audit['issued']==data['issued'],'issue')
    with (PROJECT/'AlgaDoc-outlook.csv').open(encoding='utf-8-sig') as f:
        cat={r['hydrolakes']:r for r in csv.DictReader(f)}
    seen=set()
    pairs=0
    days=set()
    count=Counter()
    for hid,lake in data['lakes'].items():
        require(all(lake[k]==cat[hid][k] for k in ('name','country')),'catalogue '+hid)
        for s in lake['series']:
            key=s['url'].rsplit('/',1)[1]
            desc=sources['products'][key]
            require(key not in seen and desc['decision']=='accepted' and desc['hydrolakes']==hid
                    and hid in desc['name_candidates'] and s['shore_screen_m']>=500
                    and desc['polygon_matches']==[{'status':'inside','hydrolakes':hid,
                                                   'shore_screen_m':s['shore_screen_m']}], 'join '+key)
            seen.add(key)
            if raw:
                check_raw(s,desc,hid)
            period=10 if s['mission']=='SEN6A' else 27
            require(s['period_days']==period and s['mission'] in ('SEN6A','S3A','S3B'), 'mission')
            last=None
            local_pairs=0
            require(len(s['rows'])==desc['retained_rows'],'row count')
            for row in s['rows']:
                d,hm,c,h,r,e,p=row
                current=date.fromisoformat(d)
                require(date(2023,1,1)<=current<cutoff and 0<=e<=.5 and p in (0,1)
                        and abs(h-r-s['offset_egm2008_m'])<=.020001 and h!=9999.99 and r!=999.99,'quality')
                if s['freeze']:
                    start,end=s['ice_months']
                    require((current.month-start)%12>(end-start)%12,'freeze interval')
                delta=flag=None
                if last:
                    interval=(current-date.fromisoformat(last[0])).days
                    require(interval>0 and c>last[2], 'chronology')
                    if c==last[2]+1 and period-1<=interval<=period+1:
                        delta=[last[0],d,interval,round(h-last[3],2)]
                        flag=bool(last[6] or p)
                        local_pairs+=1
                        count['absolute_change_over_5m_review']+=int(abs(delta[3])>5)
                days.add((hid,current))
                count['provisional']+=p
                count['records']+=1
                last=row
            pairs+=local_pairs
            require(local_pairs and s['latest_change']==delta and s['latest_change_provisional']==flag,'change')
    require(seen=={k for k,v in sources['products'].items()if v['decision']=='accepted'},'coverage')
    recent={i for i,d in days if d>=cutoff-timedelta(days=30)}
    count.update(dict(lakes=len(data['lakes']),lake_days=len(days),products=len(seen),consecutive_pairs=pairs,
                      recent_lakes=len(recent)))
    require(all(audit[k]==v for k,v in count.items()), 'aggregate totals')
    print('PASS', 'with raw observations and shoreline tests' if raw else 'package checks', dict(count))
    comparison=PROJECT/'AlgaDoc-insitu.json.gz'
    if comparison.exists():
        prior={i for i,v in json.loads(gzip.decompress(comparison.read_bytes())).items()if v.get('altimetry')}
        print('Current catalogue / existing altimetry IDs / overlap / additional IDs / recent additional IDs',
              len(cat),len(prior),len(prior & data['lakes'].keys()),len(data['lakes'].keys()-prior),len(recent-prior))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw',action='store_true')
    main(parser.parse_args().raw)
