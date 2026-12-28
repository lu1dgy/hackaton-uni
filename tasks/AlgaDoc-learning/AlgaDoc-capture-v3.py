"""Freeze published status/field bundle and pre-2023 metadata next to the independent OLCI snapshot."""
import runpy
from pathlib import Path
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-capture-v2.py'))).items() if not k.startswith('_')})
def archive(tag):return CACHE/('AlgaDoc-extra-'+safe(tag)+'.zip')
def freeze(tag):
 if not snapshot(tag).exists():capture(tag)
 out=archive(tag)
 if out.exists():
  with zipfile.ZipFile(out) as z:assert z.testzip() is None
  return
 tmp=CACHE/(out.name+'.tmp')
 d=read(snapshot(tag));cut=dt.datetime.fromisoformat(d['as_of']).timestamp()
 files={};cat={};early={}
 for f in sorted((ROOT/'catalogue').glob('*.gz')):
  if f.stat().st_mtime>cut:continue
  blob=f.read_bytes();rows=json.loads(gzip.decompress(blob))
  for s in rows:
   if s['properties']['datetime'][:4]>='2023':continue
   files[f.name]=sha(blob);val=route(s)
   assert s['id'] not in cat or val==cat[s['id']]
   cat[s['id']]=val
 for folder in ('observations','supplement'):
  for p in sorted((ROOT/folder).glob('*/*.json')):
   if p.parent.name>='2023' or p.stat().st_mtime>cut:continue
   blob=p.read_bytes();o=json.loads(blob)
   assert o['date'][:4]<'2023'
   key=str(p.relative_to(ROOT));files[key]=sha(blob);early[key]=o
 with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
  z.writestr('earlier',pack(dict(rows=early,cat=cat)))
  for key in ('outlook.csv','support.json','transfer.json','relative.json','relative-history.json.gz','observation-index.json.gz','field-samples.zip'):
   p=DATA/('AlgaDoc-'+key);blob=p.read_bytes();files[key]=sha(blob);z.writestr(key,blob)
  for key in ('forecast.py','relative.py','transfer.py','updated.py','field_import.py','batch.py'):
   blob=(SRC/key).read_bytes();files[key]=sha(blob);z.writestr(key,blob)
  z.writestr('manifest',pack(dict(files=files,olci_asof=d['as_of'],olci_sha256=sha(snapshot(tag).read_bytes()),frozen_at=dt.datetime.now(dt.timezone.utc).isoformat())))
 with zipfile.ZipFile(tmp) as z:
  assert z.testzip() is None
  support=json.loads(z.read('support.json'))
  records=list(csv.DictReader(io.StringIO(z.read('outlook.csv').decode('utf-8-sig'))))
  assert all(r['issue_UTC']==support['issued'] for r in records)
  assert len(records)==len({r['hydrolakes'] for r in records})
 tmp.replace(out)
 print(len(early),'earlier files',len(cat),'catalogue',support['issued'],len(records),'published rows',out.stat().st_size)
if __name__=='__main__':freeze(safe(sys.argv[1]))
