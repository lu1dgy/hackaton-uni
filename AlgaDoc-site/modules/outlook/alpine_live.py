"""Shared Alplakes subset screening. Public locations are selected from the reviewed index."""
import json,re,time,datetime as dt,math
from collections import Counter
import requests
from .spatial import utc
DETAILS={
 'chla':(11,'Sentinel-3 OC3','mg/m³','OC3_chla_',.01,300),
 'Zsd_lee':(8,'Sentinel-3 Secchi depth (Lee)','m','SECCHIDEPTH_Zsd_lee_',0,150),
 'tsm_binding754':(7,'Sentinel-3 turbidity (Binding 754)','FNU','COMBINE_tsm_binding754_',0,10000),
 'ST':(1,'Landsat surface temperature','°C','COLLECTION_ST_',-2,45),
 'tsm_dogliotti665':(7,'Sentinel-2 turbidity (Dogliotti 665)','FNU','POLYMER_tsm_dogliotti665_',0,10000),
 'Z490':(8,'Sentinel-2 Secchi depth (Z490)','m','SECCHIDEPTH_Z490_',0,150)}
COLS=['date_utc','mean','valid_pixels','subset_pixels','observed_utc','file','p10','p90']
CREDIT='Alplakes, Eawag (CC BY 4.0). Derived daily selection by AlgaDoc. HydroLAKES, Messager et al. (2016).'


def clean(raw,k,v,counter):
    accepted={}
    num,label,unit,prefix,low,high=DETAILS[v]
    for r in raw:
        s=r['k']
        if not (s.startswith(prefix) and r['dt'] in s and s.endswith(('_'+k+'.tif','_'+k+'_lowres.tif'))
                and re.fullmatch('[A-Za-z0-9_.-]+',s)):
            counter['file_identity']+=1;continue
        if r.get('r') not in ('True',True):
            counter['flag_r']+=1;continue
        t=dt.datetime.strptime(r['dt'],'%Y%m%dT%H%M%S').replace(tzinfo=dt.timezone.utc)
        d=t.date().isoformat()
        if d<'2016-01-01' or t>dt.datetime.now(dt.timezone.utc):
            counter['date']+=1;continue
        n,p=r['vp'],r['p']
        if type(n)!=int or type(p)!=int or n>p or n<max(3,.25*p):
            counter['coverage']+=1;continue
        m,a,b,x,y=(r.get(c) for c in ('mean','min','max','p10','p90'))
        if not (all(isinstance(z,(int,float)) and math.isfinite(z) for z in (m,a,b,x,y))
            and low<=m<=high and a<=m<=b and a<=x<=y<=b and (num!=8 or m>0)):
            counter['range']+=1;continue
        row=[d,m,n,p,t.isoformat(timespec='seconds').replace('+00:00','Z'),s,x,y]
        priority=(-n,t,s)
        if d in accepted:
            counter['repeated_date']+=1
            if accepted[d][0]<=priority:continue
        accepted[d]=(priority,row)
    return [accepted[k][1]for k in sorted(accepted)]

def scan(site,previous,deadline,issued):
    """Append only dates newer than the release. Revisit published products once a UTC day."""
    code=site['location']['key']
    if not re.fullmatch('[a-zA-Z0-9_-]+',code):raise ValueError('Unexpected Alplakes key')
    prev=previous or {}
    cache={};status={}
    for v,a in site['series'].items():
        old=prev.get(v,{})
        prior={r[0]:r for r in old.get('rows',[]) if a['end']<r[0]<=issued}
        if old.get('check')==issued and old.get('ok'):
            cache[v]=old;status[v]='up_to_date';continue
        cache[v]=dict(rows=sorted(prior.values()),check=issued,ok=False)
        sensor=a['satellite']
        if v not in DETAILS or sensor not in ('collection','sentinel2','sentinel3'):
            raise ValueError('Unregistered Alplakes series')
        if time.monotonic()>deadline-2:
            status[v]='time_limit';continue
        try:
            url=f'https://eawagrs.s3.eu-central-1.amazonaws.com/alplakes/metadata/{sensor}/{code}/{v}.json'
            if a['source']!=url:raise ValueError('Unexpected Alplakes source')
            with requests.get(url,timeout=(4,8),headers={'User-Agent':'AlgaDoc/1.0 (+https://algadoc.vercel.app/)'},stream=True,allow_redirects=False)as resp:
                if resp.status_code!=200:raise ValueError('Alplakes fetch failed')
                b=bytearray()
                for block in resp.iter_content(65536):
                    b.extend(block)
                    if len(b)>2_500_000 or time.monotonic()>deadline:raise TimeoutError()
            records=json.loads(b)
            if not isinstance(records,list)or not records:raise ValueError('Bad series')
            new=[r for r in records if r['dt'][:8]>a['end'].replace('-','')]
            rows=[r for r in clean(new,code,v,Counter()) if a['end']<r[0]<=issued]
            count=len(prior)
            prior.update({r[0]:r for r in rows})
            cache[v].update(rows=sorted(prior.values())[-45:],ok=True)
            status[v]='updated' if len(prior)>count else 'no_usable_pixels' if new and not rows else 'up_to_date'
        except (TimeoutError,requests.Timeout):status[v]='time_limit'
        except (OSError,TypeError,KeyError,IndexError,ValueError,requests.RequestException):status[v]='source_unavailable'
    return cache,status

def additions(a,update,v):
    return [r for r in (update or {}).get('alpine',{}).get(v,{}).get('rows',[]) if a['end']<r[0]<=str(utc())]

def extend(site,update):
    copy={}
    for v,a in site['series'].items():
        newer=additions(a,update,v)
        copy[v]=dict(a)
        if newer:
            extra_months={r[0][:7]for r in newer if r[0][:7]>a['end'][:7]}
            copy[v].update(latest=newer[-1],end=newer[-1][0],n=a['n']+len(newer),months=a['months']+len(extra_months))
    return dict(site,series=copy)
