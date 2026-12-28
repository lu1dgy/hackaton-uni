"""Check product routing separately from the conditional GLCD benchmark. Never score a CCI probability on GLCD."""
import runpy
globals().update({k:v for k,v in runpy.run_path(str(__import__('pathlib').Path(__file__).with_name('AlgaDoc-model.py'))).items() if not k.startswith('_')})
from modules.outlook.archive import load
from modules.outlook.features import build as cci
from modules.outlook.anomalies import probability
def run():
 data=load_data()
 fitted=json.loads((here/'AlgaDoc-fit-state.json').read_text())['models']
 path=DATA/'AlgaDoc-water.zip'
 out={'cci_archive_sha256':digest(path)}
 with check() as z,zipfile.ZipFile(path) as water:
  lakes=json.loads(z.read('lakes.json'))
  spec=json.loads(z.read('anomalies.json'))
  for h in (14,30):
   for s in [3,4]:
    t=select(data,h,s)
    active=np.zeros(len(t),bool)
    for i in np.unique(t['hydrolakes']):
     key=str(i)
     if key not in lakes:continue
     a=load(water,key)
     if not len(a):continue
     k=t['hydrolakes']==i
     assert a[-1,0]<=t['issue'][k].min()-2
     legacy=cci(a,lakes[key],t['issue'][k],h)
     if legacy:active[k]=legacy[1]
    pub=t['published'].astype(bool)
    primary=pub&~active
    archived=(t['in_power_zip']==1)
    vals={name:p_hat(t,fitted[name+str(h)]) for name in NAMES}
    vals.update(rolling=t['rolling'],tree=t['olci_free_recent_tree'],incumbent=t['incumbent'])
    vals['packaged']=np.where(archived&primary,t['incumbent'],t['rolling'])
    wx=spec['glcd'+str(h)]
    if wx['enabled']:
     recalculated=[round(probability(round(float(r['recent_season_p']),5),[round(float(r[k]),5) for k in TERMS],wx['weights']),5) for r in t]
     assert np.max(np.abs(t['incumbent']-recalculated))<.000011
    else:assert np.all(t['incumbent']==t['rolling'])
    parts={}
    for name,k in [('all_GLCD_packaged',pub),('primary_GLCD',primary),('primary_plus_POWER_in_zip',primary&archived),('secondary_GLCD',pub&active)]:
     if not k.any():continue
     parts[name]=dict(size=nobs(t[k]),brier={key:float(np.mean((t['event'][k]-v[k])**2)) for key,v in vals.items()})
    key=str(h)+'_'+('time' if s==3 else 'geographic')
    out[key]=parts
    print(key,{p:(r['size']['n'],r['size']['lakes'],round(r['brier']['packaged'],6),round(r['brier']['optical'],6)) for p,r in parts.items()})
 save('routing',out)
if __name__=='__main__':run()
