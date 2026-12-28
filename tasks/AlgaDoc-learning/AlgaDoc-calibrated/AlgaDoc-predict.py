"""Issue-only forecasts. Held answers and historical metrics are never used in this stage."""
from pathlib import Path
import runpy
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-data.py'))).items()if not k.startswith('__')})
D=np.dtype([('id','i4'),('tile','i2'),('held','?'),('issue','i2'),('lead','i1'),('ok','?'),('last','i2'),
    ('nref','i2'),('npost','i2'),('p80','f8'),('rolling','f8'),('calibration','f8'),('season','f8'),
    ('full','f8'),('fixed2020','f8'),('train_end','i2')])
def predict(group,t,h,models,validation):
    out=np.zeros((len(group),len(t)),dtype=D).view(np.recarray)
    for k in D.names:
        if D[k].kind=='f':out[k]=np.nan
    out.issue=t;out.lead=h
    cut=np.array([date(d).year-3 for d in t])
    assert set(cut)<=({2019}if validation else {2020,2021})
    out.train_end=cut
    for j,i in enumerate(group):
        out.id[j]=i
        out.tile[j],out.held[j]=spatial(i)
        a=read(i,max(t-GAP))
        r=apply['features'](a,t,h,product=PRODUCT)
        if not r:continue
        for k in ('last','ok','nref','npost','p80'):out[k][j]=r[k]
        ok=r['ok']
        out.rolling[j,ok]=r['rolling'][ok]
        assert np.all(out.last[j]<=t-GAP)
        for year in np.unique(cut):
            mask=ok&(cut==year)
            if not mask.any():continue
            for arm in ('full','season','calibration'):
                model=models[str(year)][arm+str(h)]
                out[arm][j,mask]=apply['proba'](model,r['X'][mask],t[mask],h)
            if not validation:
                fixed=models['2020']['full'+str(h)]
                out.fixed2020[j,mask]=apply['proba'](fixed,r['X'][mask],t[mask],h)
    for k in ['rolling','full','season','calibration']+([]if validation else ['fixed2020']):
        assert np.array_equal(np.isfinite(out[k]),out.ok)
        assert np.all((out[k][out.ok]>=0)&(out[k][out.ok]<=1))
    return out
def run():
    fitted()
    models=read_json('all-fits')
    forecasts={};report={}
    for h in (14,30):
        for tag,group,t in [('validation',regular,annual(2022,2022,h)),('test',ids,annual(2023,2024,h)),
                            ('external',external,annual(2023,2024,h)),('dec28',ids,np.array([anniversary]))]:
            label=tag+str(h)
            a=predict(group,t,h,models,tag=='validation')
            forecasts[label]=a
            report[label]=dict(expected=a.size,issued=int(a.ok.sum()),first=iso(t.min()),last=iso(t.max()),
                               max_water_date=iso(a.last.max()),eligible_ids=int(a.ok.any(axis=1).sum()))
            print(label,a.size,int(a.ok.sum()),flush=True)
    npz('forecasts',**forecasts)
    write('predicted',dict(fit=sha(file('fit.json')),forecasts=sha(file('forecasts.npz')),calendar=report))
if __name__=='__main__':run()
