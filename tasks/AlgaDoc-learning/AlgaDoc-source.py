"""Freeze the local source selection once. No calls to download or rebuild functions."""
from pathlib import Path
import os, sys, io, csv, gzip, json, hashlib, zipfile, datetime as dt
from collections import Counter
here=Path(__file__).resolve().parent
root=here.parents[1]
sys.path.insert(0,str(root))
sys.dont_write_bytecode=True
import numpy as np
from modules.outlook.archive import DATA,day,iso
from modules.outlook.prepare import held
research=Path.home()/'.cache/algadoc/research'
tmp=Path.home()/'.cache/algadoc/parallel/AlgaDoc-learning'
snap=tmp/'AlgaDoc-inputs.zip'
manifest=here/'AlgaDoc-manifest.json'
assert Path(os.environ['TMPDIR']).resolve()==tmp.resolve()
assert all(os.environ[k]=='1' for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','VECLIB_MAXIMUM_THREADS'))
def digest(p):
 with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def save(name,obj):
 f=tmp/('AlgaDoc-'+name+'.json')
 f.write_text(json.dumps(obj,ensure_ascii=False,indent=1,sort_keys=True,allow_nan=False)+'\n')
 f.replace(here/f.name)
def check():
 m=json.loads(manifest.read_text())
 if digest(snap)!=m['sha256']:raise ValueError('Changed local snapshot')
 for k,v in m['core'].items():
  if digest(root/k)!=v:raise ValueError('Changed project code: '+k)
 return zipfile.ZipFile(snap)
def freeze():
 if snap.exists() or manifest.exists():
  with check() as z: print('Frozen',len(z.namelist()))
  return
 meta=json.loads((research/'zenMOD2').read_bytes())
 assert meta['id']==22912781 and meta['metadata']['publication_date']=='2026-10-02'
 selected={}; dates=Counter()
 core=['archive','prepare','modelfeatures','features','anomalies','updated','score','sources']
 m=dict(core={f'modules/outlook/{k}.py':digest(DATA.parent/(k+'.py')) for k in core},
        observed_utc=dt.datetime.now(dt.timezone.utc).isoformat(),files=selected,
        doi=meta['doi'],publication=meta['metadata']['publication_date'],
        application={f'{k}.py':digest(DATA.parent/(k+'.py')) for k in
         ['forecast','secondary','modstudy','fresh','transfer','meteorology','power','train','olci','modis']})
 pending=tmp/'AlgaDoc-snapshot.tmp'
 with zipfile.ZipFile(pending,'w',zipfile.ZIP_DEFLATED,compresslevel=2) as z:
  def add(f,key):
   b=f.read_bytes()
   selected[key]=hashlib.sha256(b).hexdigest()
   z.writestr(key,b)
   return b
  for key in ('GLCD.zip','measurements.zip','lakes.json','more-lakes.json.gz','outlook.csv','coverage.csv','GLCD-models.json.gz','GLCD-validation.json','anomalies.json','observation-audit.json','power-anomalies.json.gz'):
   add(DATA/('AlgaDoc-'+key),key)
  add(research/'zenMOD2','zenMOD2')
  geom=json.loads((research/'extra-geometry.json').read_bytes())
  z.writestr('extra.json',json.dumps({i:v['meta'] for i,v in geom.items()},sort_keys=True))
  ids=set(zipfile.ZipFile(DATA/'AlgaDoc-GLCD.zip').namelist())
  m['published_lakes']=len(ids)
  stamp=json.loads(add(research/'processed-301.json','processed-301.json'))
  assert any(f['key']==stamp[0] and f['checksum']==stamp[1] and f['size']==stamp[2] for f in meta['files'])
  for p in sorted((research/'modis').glob('*.npz')):
   if 301<=int(p.stem)<=400 and p.stem not in ids:
    add(p,'modis/'+p.name)
    ids.add(p.stem)
  with zipfile.ZipFile(DATA/'AlgaDoc-POWER.zip') as power:
   m['power_archive_sha256']=digest(DATA/'AlgaDoc-POWER.zip')
   m['published_power']=[]
   for i in sorted(ids,key=int):
    p=research/'power'/(i+'.npz')
    if p.exists():
     b=add(p,'power/'+p.name)
     if p.name in power.namelist():
      assert b==power.read(p.name)
      m['published_power'].append(i)
  for p in sorted((research/'olci/observations').glob('*/*.json')):
   if '2023'<=p.parent.name<='2026':
    add(p,'olci/'+p.name)
    dates[p.parent.name]+=1
  for p in sorted((research/'olci/catalogue').glob('*.json.gz')):
   if p.name.split('_')[-1][:4]>='2023':add(p,'catalogue/'+p.name)
  m['olci_scenes']=dict(dates)
 pending.replace(snap)
 m['sha256']=digest(snap)
 save('manifest',m)
 print(snap.name,m['sha256'],snap.stat().st_size,dates,'POWER',sum(k.startswith('power/') for k in selected))
def get_meta(z):
 base=json.loads(z.read('lakes.json'))
 extra=json.loads(gzip.decompress(z.read('more-lakes.json.gz')))
 assert not set(base)&set(extra)
 return json.loads(z.read('extra.json'))|base|extra
def get_zip(z,key):return zipfile.ZipFile(io.BytesIO(z.read(key+'.zip')))
def tile(lat,lon):return int((lat+90)//5)*100+int((lon+180)//5)
def output(name,headers,rows):
 f=tmp/('AlgaDoc-'+name+'.csv')
 with f.open('w',newline='') as h:
  w=csv.writer(h)
  w.writerow(headers)
  w.writerows(rows)
 f.replace(here/f.name)
if __name__=='__main__':freeze()
