"""Daily issuance over the full test period. No information on future target visits is used."""
from pathlib import Path
import runpy
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-core.py'))).items()if not k.startswith('__')})
model=source('model')
D=np.dtype([('station','i4'),('lake','i4'),('block','i4'),('north','?'),('issue','i2'),('latest','i2'),('diskday','i2'),
            ('n','i2'),('n_season','i2')]+[(k,'f8') for k in ('median','seasonal','last','history','secchi','winner')])
def build(groups,code,h,lag,weights):
    t=grid('test',h)
    parts=[];excluded=0;roster=0
    for s in groups.values():
        if s['method']!=code:continue
        if s['split']=='overlap':
            excluded+=1
            continue
        roster+=1
        f=model['features'](s['water'][:,:2],s['disk'][:,:2],t,h,lag)
        if not f:continue
        b=np.empty(len(f['issue']),dtype=D).view(np.recarray)
        b.station=s['station'];b.lake=s['lake'];b.north=s['split']=='geo';b.block=s['block']
        for k in ('issue','latest','diskday','n','n_season','median','seasonal','last'):b[k]=f[k]
        for arm in model['ARMS']:
            b[arm]=model['estimate'](weights[arm],f) if arm in weights else np.nan
        b.winner=b[weights['winner']]
        assert np.isfinite(b.winner).all() and (b.winner>0).all() and (b.issue-lag>=b.latest).all() and (b.issue-lag>=b.diskday).all()
        parts.append(b)
    answer=np.concatenate(parts).view(np.recarray)
    assert not set(answer.lake[answer.north])&set(answer.lake[~answer.north])
    assert not set(answer.station[answer.north])&set(answer.station[~answer.north])
    assert not set(answer.block[answer.north])&set(answer.block[~answer.north])
    return answer,dict(roster=roster,excluded_overlap=excluded,calendar_days=len(t),eligible_forecasts=len(answer),
            active_stations=len(np.unique(answer.station)),first=iso(t[0]),last=iso(t[-1]),max_water_input=iso(answer.latest.max()))
def run():
    fitted()
    weights=obj('weights')['models']
    groups=load(bounds('test')[1])
    arrays={};coverage={}
    for code in METHODS:
        for h in (14,30):
            for lag in (14,30):
                key=f'{code}_{h}_{lag}'
                arrays[key],coverage[key]=build(groups,code,h,lag,weights[f'{code}_{h}'])
                print(key,len(arrays[key]),flush=True)
    npz('forecasts',**arrays)
    write('predicted',dict(fit=sha(file('fit.json')),forecasts=sha(file('forecasts.npz')),daily_coverage=coverage))
if __name__=='__main__':run()
