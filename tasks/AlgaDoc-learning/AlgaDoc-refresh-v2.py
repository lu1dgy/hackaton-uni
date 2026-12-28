"""One incremental snapshot. Stage all deliverables privately and validate them before publishing locally."""
import runpy,sys,json,os
from pathlib import Path
def module(key):return runpy.run_path(str(Path(__file__).with_name('AlgaDoc-'+key+'-v2.py')))
capture=module('capture');audit=module('audit');check=module('check');plan=module('import')
CACHE=capture['CACHE'];HERE=capture['HERE'];safe=capture['safe'];sha=capture['sha']
def run(tag,previous,version,queue,replay):
 stage=CACHE/('AlgaDoc-stage-'+version)
 stage.mkdir(exist_ok=True)
 if not replay:
  if any((HERE/('AlgaDoc-OLCI-'+k+'-'+version+'.csv')).exists()for k in ('pairs','scenes','geometry','deficits')):raise FileExistsError('Use new release suffix, never replace an earlier export.')
  if not capture['snapshot'](tag).exists():capture['capture'](tag)
 audit['run'](tag,previous,version,stage)
 if queue:plan['create'](tag,version,stage,live=not replay)
 checks=check['run'](tag,version,stage)
 outputs=sorted(p for p in stage.iterdir() if p.name.startswith('AlgaDoc-OLCI-') and p.suffix in ('.csv','.json') and '-verification-' not in p.name)
 if replay:
  for p in outputs:
   original=HERE/p.name
   if '-import-' in p.name:
    a,b=[json.loads(q.read_bytes()) for q in [p,original]]
    a.pop('live_importer');b.pop('live_importer');assert a==b
   else:assert sha(p.read_bytes())==sha(original.read_bytes()),p.name
  print('Reproduced',len(outputs),'outputs, excluding current live importer status')
  return
 rec=dict(snapshot=tag,prior=previous,snapshot_sha256=sha(capture['snapshot'](tag).read_bytes()),checks=checks,
  sha256={p.name:sha(p.read_bytes()) for p in outputs},scripts={p.name:sha(p.read_bytes())for p in HERE.glob('AlgaDoc-*-v2.py')})
 receipt=stage/('AlgaDoc-OLCI-verification-'+version+'.json')
 audit['save_json'](receipt,rec)
 if queue:
  scene=stage/('AlgaDoc-OLCI-scenes-'+version+'.csv')
  result=plan['check_import'](capture['read'](capture['snapshot'](tag)),scene,True)
  if result['rejected']:raise ValueError('Source changed after planning. Capture under a new name.')
 for p in sorted([*outputs,receipt],key=lambda q:'-scenes-' in q.name):
  if (HERE/p.name).exists():raise FileExistsError(p.name)
  p.replace(HERE/p.name)
if __name__=='__main__':
 tag=safe(sys.argv[1]);previous=safe(sys.argv[2]);version=safe(sys.argv[3])
 assert version=='v2' or version.startswith('v2-')
 run(tag,previous,version,'--plan' in sys.argv,'--replay' in sys.argv)
