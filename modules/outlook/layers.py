"""Disjoint depth classes for station data. No field measurement replaces satellite skin temperature."""
import math
from collections import defaultdict
UNITS={'m':1.,'meter':1.,'meters':1.,'metre':1.,'metres':1.,'cm':.01,'ft':.3048,'feet':.3048,'in':.0254}
LABELS={'satellite':'Satellite surface','shallow':'Field 0–1 m or labelled surface','deep':'Deeper profile or bottom',
        'mixed':'Depth interval crosses 1 m','unknown':'Depth unspecified or unresolved'}
def number(x):
    try:
        f=float(x)
        if math.isfinite(f) and f>=0:return f
    except (ValueError,TypeError):pass

def layer(top,unit='m',bottom=None,method=''):
    tag=(method or '').lower().strip()
    if tag in ('bottom','fondo') or tag.startswith('intermedio'):return 'deep'
    if tag=='scum':return 'unknown'
    if top in (None,'') and bottom in (None,''):
        return 'shallow' if tag in ('surface','superficie')else 'unknown'
    factor=UNITS.get((unit or '').lower().strip())
    lo=number(top)
    hi=lo if bottom in (None,'') else number(bottom)
    if not factor or lo is None or hi is None or hi<lo:return 'unknown'
    if lo*factor>1:return 'deep'
    return 'mixed' if hi*factor>1 else 'shallow'

def depth_label(top,unit='m',bottom=None,method=''):
    if top in (None,'') and bottom in (None,''):
        return method if method and method.lower() in ('bottom','surface','superficie','fondo','scum')else 'unspecified'
    text='?' if top in (None,'') else str(top)
    if bottom not in (None,''):text+='–'+str(bottom)
    return text+' '+(unit or 'unit unknown')

class Temperature:
    def __init__(self,add):
        self.add=add
        self.details=defaultdict(dict)
    def record(self,src,kind,d,i,c,site,t,top,unit='m',bottom=None,method='',tu='°C',n=1):
        key=layer(top,unit,bottom,method)
        self.add(1,src,kind,n,d,d,i,c,site,key)
        if not i:return
        entry=self.details[str(i)].setdefault((src,key),dict(source=src,layer=key,label=LABELS[key],n=0,start=d,end=d,unit_of_count=kind))
        entry['n']+=n
        entry['start']=min(entry['start'],d)
        if d>=entry['end']:
            entry.update(end=d,site=str(site),value=t,unit=tu,depth=depth_label(top,unit,bottom,method))
    def index(self):
        return {i:sorted(x.values(),key=lambda r:(list(LABELS).index(r['layer']),r['source']))for i,x in self.details.items()}
