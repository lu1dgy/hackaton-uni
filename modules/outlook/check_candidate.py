"""Independent checks on the frozen 2024 optical trial. No operational model promotion."""
import csv,io,json,hashlib,zipfile
from collections import Counter
import numpy as np
from .archive import DATA,CACHE,day,iso
from .features import bounds
from .prepare import held
from .train import metrics

def run():
    root=DATA.parents[2]/'tasks/AlgaDoc-learning'
    inputs=json.loads((root/'AlgaDoc-inputs.json').read_text())
    p=root/'AlgaDoc-pairs.npy'
    with p.open('rb')as f:assert hashlib.file_digest(f,'sha256').hexdigest()==inputs['table_sha256']
    a=np.load(p,allow_pickle=False,mmap_mode='r')
    m=a[(a['wx_end']>=0)&(a['split']!=0)]
    cols=['hydrolakes','issue','lead']
    assert len(np.unique(m[cols]))==len(m)
    assert np.all(m['last_day']<=m['issue']-3) and np.all(m['last_day']>=m['issue']-30)
    assert np.all(m['wx_end']==m['issue']-5)
    assert np.all(m['target_start']==m['issue']+m['lead']) and np.all(m['target_end']==m['target_start']+6)
    assert not np.any(m['asof_available'])
    result={'table_sha256':inputs['table_sha256'],'enabled':False,'reason':'No current observations on the GLCD scale. Uncertain improvement in new geographic blocks.'}
    fit=m[m['split']==1];dev=m[m['split']==2];test=m[m['split']>=3]
    assert fit['target_end'].max()<dev['last_day'].min() and dev['target_end'].max()<test['last_day'].min()
    assert not set(m['tile'][m['split']==4])&set(m['tile'][m['split']!=4])
    assert not set(m['hydrolakes'][m['split']==4])&set(m['hydrolakes'][m['split']!=4])
    def count(sample):
        return dict(rows=len(sample),lakes=len(set(sample['hydrolakes'])),dates=len(set(sample['last_day'])),
              inputs=len(set(zip(sample['hydrolakes'],sample['last_day']))),through=iso(sample['target_end'].max()))
    for name,rows in [('fit',fit),('development',dev),('test',test),('fit_inputs_since_2023',fit[fit['last_day']>=day('2023-01-01')])]:
        result[name]={str(h):count(rows[rows['lead']==h])for h in (14,30)}
    verified=0
    with zipfile.ZipFile(DATA/'AlgaDoc-GLCD.zip')as z:
        for i in np.unique(m['hydrolakes']):
            v=m[m['hydrolakes']==i]
            assert all(v['held']==held(*map(float,[v['latitude'][0],v['longitude'][0]])))
            series=np.frombuffer(z.read(str(i)),dtype='<f4').reshape(3,-1).T.astype(float)
            y,n=bounds(series,v['issue'],v['lead'])
            assert np.all(n==v['days']) and np.allclose(y,v['median_mg_m3'])
            ix=np.searchsorted(series[:,0],v['issue']-3,side='right')-1
            assert (ix>=0).all() and (series[ix,0]==v['last_day']).all()
            assert np.allclose(series[ix,1],v['last_mg_m3'])
            verified+=len(v)
    result['pairs_verified_against_publication']=verified
    data=list(csv.DictReader((root/'AlgaDoc-test-predictions.csv').open()))
    index={(int(r['hydrolakes']),day(r['issue']),int(r['lead'])):r for r in data}
    assert len(index)==len(test)==len(data)
    for split,group in [(3,'time'),(4,'geography')]:
        for h in (14,30):
            v=test[(test['split']==split)&(test['lead']==h)]
            rows=[index[r['hydrolakes'],r['issue'],h]for r in v]
            assert all(int(r['event'])==y for r,y in zip(rows,v['event']))
            p=np.asarray([float(r['optical']) for r in rows])
            assert np.all((p>=0)&(p<=1))
            result[group+str(h)]=metrics(v['event'],p,v['rolling'],v['hydrolakes'])
            z=result[group+str(h)]
            print(group,h,z['n'],z['lakes'],round(z['brier'],6),round(z['season_brier'],6),z['lake_ci95'])
    print(verified,'verified',result['fit_inputs_since_2023'])
    (DATA/'AlgaDoc-2024-test.json').write_text(json.dumps(result,allow_nan=False,indent=1))
if __name__=='__main__':run()
