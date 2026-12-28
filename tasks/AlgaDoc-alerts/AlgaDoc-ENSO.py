"""AlgaDoc retrospective comparison by NOAA RONI phase after issuing the forecasts."""
import argparse, datetime as dt, hashlib, importlib, json, re, sys
from pathlib import Path
import numpy as np
from scipy.special import expit

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
ext=importlib.import_module('AlgaDoc-external')
audit=importlib.import_module('AlgaDoc-external-check')
r=ext.r
RONI=HERE/'AlgaDoc-RONI.json'
URL='https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/enso/roni/'
dest=HERE.parents[1]/'design/globe/assets/AlgaDoc-ENSO.json'
sha=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()


def extract(path):
    src=path.read_text()
    seasons='DJF JFM FMA MAM AMJ MJJ JJA JAS ASO SON OND NDJ'.split()
    assert re.findall(r'<abbr>([A-Z]{3}) ',src)[:12]==seasons and 'ERSST.v6' in src
    entries={}
    for year in (2023,2024):
        row=src.split('>'+str(year)+'</p></th>')[1].split('</tr>')[0]
        flags=re.findall(r'class="roni-(\w+)"[^>]*>([\d.\-]+)<',row)
        assert len(flags)==12
        for month,(phase,value) in enumerate(flags,start=1):
            assert phase in ('warm','normal','cold')
            entries[f'{year}-{month:02}']=dict(season=seasons[month-1],value=float(value),phase=phase)
    record=dict(source=URL,provider='NOAA Climate Prediction Center',variable='RONI',dataset='ERSST.v6',
                units='degrees Celsius',retrieved='2026-12-28',html_sha256=sha(path),central_month=entries)
    RONI.write_text(json.dumps(record,indent=1)+'\n')


def load():
    meta=json.loads(RONI.read_bytes())
    assert meta['source']==URL and meta['variable']=='RONI'
    by=meta['central_month']
    warm=[key for key,o in by.items() if o['phase']=='warm']
    assert warm==['2023-07','2023-08','2023-09','2023-10','2023-11','2023-12','2024-01','2024-02']
    matched=[]
    for year in (2023,2024):
        d=dt.date(year,1,1)
        while d.year==year:
            if d.strftime('%Y-%m') in warm and (d.month,d.day)!=(2,29):
                other=d.replace(year=4047-year)
                assert by[other.strftime('%Y-%m')]['phase']=='cold'
                matched.append((r.day(str(d)),r.day(str(other))))
            d+=dt.timedelta(days=1)
    return meta,matched


def summary(y,p,baseline,call,valid):
    total=int(y.sum())
    found=int(y[call].sum())
    false=int(call.sum()-found)
    water=float(((y[valid]-p[valid])**2).mean())
    season=float(((y[valid]-baseline[valid])**2).mean())
    return dict(crossings=total,detected=found,missed=total-found,false_alerts=false,
                precision=found/(found+false),recall=found/total,trend_brier=water,
                season_brier=season,skill=1-water/season)


def probability(x,model):
    w=model['weights']
    return expit(x[:,r.W:r.W+len(w)]@w+model['intercept'])


def evaluate(prior,fresh,before,external,pairs):
    h=before['lead_days']
    model=before['models']['trend']
    assert external['lead_days']==h and external['assumed_latency_days']==before['assumed_latency_days']==3
    dev=audit.development(prior,h,3)
    subset={k:(a,p80,cell,True) for k,(a,p80,cell,_)in fresh.items() if cell not in dev}
    # No phase or paired-day information enters scoring.
    z=r.arrays(subset,h,3).astype(float)
    p=probability(z,model)
    season=probability(z,before['models']['season'])
    ok=z[:,6]==0
    truth=z[:,7]
    calls=ok&(p>model['threshold'])
    group=external['unseen_cells']
    test=group['methods']['trend']
    assert group['calendar_lakes']==len(subset) and group['issue_days']==len(z)
    assert group['observed_onsets']==int((truth==1).sum())
    for key,mask in [('detected',calls&(truth==1)),('false_alerts',calls&(truth==0)),('unverified',calls&(truth<0))]:
        assert int(mask.sum())==test[key]
    n=r.END-r.TEST-h
    assert z.shape[0]==n*len(subset)
    idx=np.arange(len(z)).reshape(len(subset),n)
    assert np.array_equal(z[idx[:,0],0],list(subset))
    assert np.all(z[idx,4]==np.arange(r.TEST+h,r.END)[None,:])
    cut=np.array([(w,c)for w,c in pairs if min(w,c)>=r.TEST+h],int)
    warm,cold=[idx[:,u-r.TEST-h] for u in cut.T]
    for i,(a,p80,_,_) in enumerate(subset.values()):
        values={int(t):chl for t,chl,sd in a}
        for slots in (warm[i],cold[i]):
            target=z[slots,4].astype(int)
            flags=[int(values[t]>p80 and values[t-1]<=p80) if t in values and t-1 in values else -1 for t in target]
            assert np.array_equal(truth[slots],flags)
    both=(truth[warm]>=0)&(truth[cold]>=0)
    w,c=warm[both],cold[both]
    assert (z[w,0]==z[c,0]).all()
    valid=ok[w]&ok[c]
    out=dict(lead_days=h,input_delay_days=3,candidate_pairs=int(warm.size),
        observed_pairs=len(w),lakes=len(set(z[w,0])),cells=len(set(z[w,1])),
        jointly_scored_pairs=int(valid.sum()),jointly_scored_lakes=len(set(z[w[valid],0])))
    for key,rows in [('warm',w),('cold',c)]:
        out[key]=summary(truth[rows],p[rows],season[rows],calls[rows],valid)
    print(h,out['lakes'],len(w),int(valid.sum()),out['warm'],out['cold'],flush=True)
    return out


def run():
    prior,fresh,fit,spec=ext.fixed()
    extfile=json.loads(ext.outpath.read_bytes())
    assert all(extfile[k]==v for k,v in spec.items())
    meta,pairs=load()
    report=dict(schema='AlgaDoc-ENSO/1',index=meta,source_revision=ext.NEW,
                protocol_sha256=sha(HERE/'AlgaDoc-ENSO.md'),script_sha256=sha(Path(__file__)),
                source_sha256=sha(RONI),external_sha256=sha(ext.outpath),prediction_input=False,
                runs=[evaluate(prior,fresh,v,b,pairs) for v,b in zip(fit['runs'],extfile['runs'],strict=True)
                      if v['assumed_latency_days']==3])
    assert len(report['runs'])==3
    dest.write_text(json.dumps(report,indent=1,allow_nan=False)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--source-html',type=Path)
    args=parser.parse_args()
    if args.source_html:extract(args.source_html)
    run()
