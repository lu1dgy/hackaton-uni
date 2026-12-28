"""AlgaDoc. Accept only completed, geometrically identical Sentinel-2 rows.
Keep the queue snapshot, row hashes and new local input files available for offline replay.
"""
import argparse, importlib, json, tempfile, zipfile
from pathlib import Path

q=importlib.import_module('AlgaDoc-queue')
op=q.op
home=op.CACHE/'AlgaDoc-extension'
manifest=op.HERE/'AlgaDoc-extension-manifest.json'
bundle=op.HERE/'AlgaDoc-extension-inputs.zip'


def copy_new(group,reader):
    dest=op.CACHE/'lakes'/str(group['id'])
    dest.parent.mkdir(exist_ok=True)
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=home) as tmp:
            draft=Path(tmp)/str(group['id'])
            draft.mkdir()
            for name,digest in group['files'].items():
                assert Path(name).name==name and name.startswith('AlgaDoc-')
                raw=reader(name)
                assert op.digest(raw)==digest
                (draft/name).write_bytes(raw)
            if dest.exists():raise RuntimeError('Concurrent import')
            draft.rename(dest)
    for name,digest in group['files'].items():
        assert op.digest((dest/name).read_bytes())==digest, (group['id'],name)


def check(data):
    assert data['bundle']==op.digest(bundle.read_bytes())
    with zipfile.ZipFile(bundle) as z:
        assert z.testzip() is None
        for group in data['groups']:
            assert int(group['id'])>0
            copy_new(group,lambda name:z.read(str(group['id'])+'/'+name))
    selected={group['id']for group in data['groups']}
    src={k:paths for k,paths in op.discover().items() if k in selected}
    output=op.compile_history(op.DAY(data['cutoff']),src)
    assert not output['issues'] and output['stats']==data['stats']
    assert selected=={v['hydrolakes']for v in output['lakes']}
    for x in output['lakes']:
        v=next(g for g in data['groups']if g['id']==x['hydrolakes'])
        assert v['grid_sha256']==x['grid_sha256']
        assert v['dates']==[d['date']for d in x['days']]
    print('Verified',data['stats'],flush=True)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--accept',action='store_true')
    p.add_argument('--restore',action='store_true')
    args=p.parse_args()
    if args.restore:
        home.mkdir(exist_ok=True,parents=True)
        check(json.loads(manifest.read_bytes()))
        return
    selection=home/'AlgaDoc-selection.json'
    plan=json.loads(selection.read_bytes())
    t=json.loads((home/'AlgaDoc-transfer.json').read_bytes())
    assert 0<=t['received']<=t['charged']<=q.transport.LIMIT
    accepted={};skipped={}
    for k,v in plan['state'].items():
        if v['status']!='done':
            skipped[k]=v['status']
            continue
        files=sorted((home/'lakes'/k).glob('AlgaDoc-*'))
        assert all(f.is_file() and not f.is_symlink() for f in files)
        assert any(f.name=='AlgaDoc-polygon.json' for f in files)
        assert any(f.name.endswith('.json.gz') for f in files)
        accepted[int(k)]=files
    assert accepted
    result=op.compile_history(op.DAY(plan['as_of']),accepted)
    assert not result['issues'],result['issues'][:3]
    assert result['stats']['lakes']==len(accepted)
    original=op.discover()
    groups=[]
    for lake in result['lakes']:
        k=lake['hydrolakes']
        assert k not in original,('existing site',k)
        assert lake['grid_sha256']==plan['state'][str(k)]['grid_sha256']
        hashes={file.name:op.digest(file.read_bytes())for file in accepted[k]}
        groups.append(dict(id=k,country=lake['country'],grid_sha256=lake['grid_sha256'],
                           dates=[d['date']for d in lake['days']],files=hashes))
    print('Eligible',result['stats'],'countries',len({g['country']for g in groups}),flush=True)
    if not args.accept:return
    assert not bundle.exists() and not manifest.exists()
    assert not any(v['status']=='running' for v in plan['state'].values())
    with zipfile.ZipFile(bundle,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
        for k,files in accepted.items():
            for file in files:z.writestr(str(k)+'/'+file.name,file.read_bytes())
        z.writestr(selection.name,selection.read_bytes())
    data=dict(schema='AlgaDoc-extension/1',cutoff=plan['as_of'],groups=groups,not_used=skipped,
         acquisition=t,stats=result['stats'],bundle=op.digest(bundle.read_bytes()),archive_sha256=op.digest(selection.read_bytes()),
         source=op.spatial.S2,polygons=op.spatial.HYDRO,
         credit='Contains modified Copernicus Sentinel-2 data, 2023–2026. Lake polygons from HydroLAKES, Messager et al.')
    manifest.write_text(json.dumps(data,indent=1,ensure_ascii=False)+'\n')
    check(data)


if __name__=='__main__':main()
