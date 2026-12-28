"""Auditable point-to-cell screening, separate from lake-day co-occurrence and calibration."""
from pathlib import Path
import csv,gzip,io,datetime as dt,runpy,json,math,hashlib,zipfile,collections
import numpy as np
root=Path(__file__).resolve().parent
F=runpy.run_path(str(root/'AlgaDoc-field.py'))
I=runpy.run_path(str(root/'AlgaDoc-import.py'))
C=F['C']
def raw(key):return F['file'](key)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
fields={r['id']:r for r in I['samples'](metric='chlorophyll',history=True)}
matches=[r for r in I['read']('matches.csv.gz') if r['status']=='potential']
olci={r['field_id']:r for r in json.loads(raw('OLCI.json').read_bytes())}
datasets={}
details=[]
archives={}
# This comparison is separate from the day-level GLCD values in AlgaDoc-measurements.zip.
with zipfile.ZipFile(F['file']('GLCD.zip',F['D'])) as z:
    for k in sorted({m['hylak_id'] for m in matches if m['sensor']=='glcd'}):
        if k not in z.namelist():continue
        matrix=np.frombuffer(z.read(k),'<f4').reshape(3,-1).T
        archives[k]={str(dt.date(2000,1,1)+dt.timedelta(days=int(d))):float(v) for d,v,_ in matrix}
        assert len(archives[k])==len(matrix)
for m in matches:
    r=fields[m['id']]
    key=m['hylak_id']
    assert r['hylak_id']==key and r['date']==m['date']
    when=dt.datetime.fromisoformat(r['date']+'T'+r['time_local']) if r['time_local'] else None
    out=dict(id=r['id'],hylak_id=key,date=r['date'],sensor=m['sensor'],station=r['station'],field_ug_L=r['value'],
        product_lake_mg_m3=m['satellite_value'],pixel_mg_m3='',pixel_row='',pixel_col='',center_distance_m='',
        usable_3x3='',overpass_utc='',offset_minutes='',pixel_flags='',pixel_screen='not_examined',
        time_screen='unknown',eligible_for_calibration=0,reason='no direct cell check')
    if m['sensor']=='glcd' and key in ('1430','1479') and r['country']=='China':
        if key not in datasets:
            with np.load(raw('GLCD-'+key+'.npz'),allow_pickle=False) as d:datasets[key]=dict(d)
        a=datasets[key]
        if m['date'] in a:
            grid=a[m['date']]
            assert abs(np.mean(grid[grid>=0])-float(m['satellite_value']))<1e-5
            assert abs(archives[key][m['date']]-float(m['satellite_value']))<1e-4
            axes=[a[k+'Dim_MODIS_Grid_2D'].astype(float) for k in 'XY']
            # Authalic radius and central meridian as stored in MODIS_Sinusoidal_Tiling_System.
            radius=6371007.181
            lo,la=map(math.radians,(float(r['lon']),float(r['lat'])))
            uv=[radius*lo*math.cos(la),radius*la]
            indices=[]
            for axis,position in zip(axes,uv):
                assert np.all((np.diff(axis)>229)&(np.diff(axis)<234))
                ix=int(np.searchsorted((axis[:-1]+axis[1:])/2,position))
                assert 0<ix<len(axis)-1 and abs(axis[ix]-position)<117
                indices.append(ix)
            x,y=indices
            dist=math.hypot(uv[0]-axes[0][x],uv[1]-axes[1][y])
            center=grid[y,x]
            window=grid[y-1:y+2,x-1:x+2]
            ok=np.isfinite(window)&(window>=0)
            out.update(pixel_mg_m3=round(center,7) if ok[1,1] else '',pixel_row=y,pixel_col=x,
                center_distance_m=round(dist,2),usable_3x3=int(ok.sum()),pixel_flags='model_valid' if ok[1,1] else 'fill',
                pixel_screen='value_present' if ok[1,1] else 'no_value',
                reason='daily model; exact overpass unavailable' if ok[1,1] else 'cell unavailable; no substitution')
    elif m['sensor']=='olci':
        if r['id'] in olci:
            x=olci[r['id']]
            assert x['scene']==m['scene'] and x['hylak_id']==key
            stamp=dt.datetime.fromisoformat(x['utc'])
            offset=(when-stamp).total_seconds()/60
            good=x['valid'][1][1];n=int(np.sum(x['valid']))
            out.update(pixel_mg_m3=round(x['mg_m3'][1][1],7) if good else '',pixel_row=x['center_row'],
                pixel_col=x['center_col'],center_distance_m=x['distance_m'],usable_3x3=n,overpass_utc=x['utc'],
                offset_minutes=round(offset,2),pixel_flags='|'.join(x['flags_center']),
                pixel_screen='limited_support' if good and n<5 else ('value_present' if good else 'qa_rejected'),
                time_screen='within_3h' if abs(offset)<=180 else 'outside_3h',
                reason=('fewer than 5 of 9 usable cells; station radius 200 m' if good else 'center failed WQSF; no substitution'))
        elif when and when.tzinfo:
            start=dt.datetime.strptime(m['scene'].split('_')[4],'%Y%m%dT%H%M%S').replace(tzinfo=dt.timezone.utc)
            stop=dt.datetime.strptime(m['scene'].split('_')[5],'%Y%m%dT%H%M%S').replace(tzinfo=dt.timezone.utc)
            if when<start-dt.timedelta(hours=3) or when>stop+dt.timedelta(hours=3):
                out.update(time_screen='outside_3h',reason='outside +/-3h of entire granule; no pixel retrieved')
    details.append(out)
F['write']('pixel-audit.csv',list(details[0]),details)
ledger=[json.loads(r) for r in raw('transfer.jsonl').read_text().splitlines()]
inputs=[r for r in ledger if r['key'].startswith('olci-fi-') or r['key'] in ('fi-item.json','satmeta.json')]
assert all(digest(raw(r['key']))==r['sha256'] for r in inputs)
report=dict(inputs=inputs,archive='0001401-0001500.tar.zst',archive_md5=runpy.run_path(str(root/'AlgaDoc-glcd.py'))['digest'],
    derived={k:digest(raw(k)) for k in ('GLCD-1430.npz','GLCD-1479.npz','OLCI.json')},
    sha256=digest(root/'AlgaDoc-pixel-audit.csv'),field_sha256=digest(root/'AlgaDoc-field.csv.gz'),
    matches_sha256=digest(root/'AlgaDoc-matches.csv.gz'),GLCD_sha256=digest(F['file']('GLCD.zip',F['D'])),
    counts=collections.Counter(d['sensor']+':'+d['pixel_screen'] for d in details),
    confirmed_calibration_pairs=0)
F['save']('pixel-inputs.json',report)
print('pixels',report['counts'])
