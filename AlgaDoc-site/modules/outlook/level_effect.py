"""Local stage adjustment. Public inference and hindcasts share the same windows."""
from functools import lru_cache
import gzip
import json
import math

from .archive import DATA, day, iso
from . import level_series

FILE = DATA/'AlgaDoc-level-models.json.gz'
DELAY = 7
SHIFT = 28
CCI = 'Lakes_cci'
GLCD = 'GLCD250-MOD'


@lru_cache(maxsize=1)
def models():
    return json.loads(gzip.decompress(FILE.read_bytes()))['models']


def sample(values, period, issue):
    """Two disjoint trailing means, always within the same datum and track."""
    width = {1:7, 10:14}.get(period, 28)
    end = int(issue)-DELAY
    rows = []
    for last in (end, end-SHIFT):
        group = [(k,values[k]) for k in range(last-width+1,last+1) if k in values]
        rows.append(group)
    now, previous = rows
    result = dict(window_days=width, counts=[len(r) for r in rows], lag_days=DELAY,
                  shift_days=SHIFT, window_end=iso(end))
    if now:
        result.update(through=iso(now[-1][0]), level_m=sum(v for _,v in now)/len(now))
    # Incomplete daily windows may be displayed as sensitivities but never accepted.
    minimum = 5 if period==1 else 1
    result['complete'] = min(result['counts']) >= minimum
    if min(result['counts']) >= (3 if period==1 else 1):
        result['change_m'] = result['level_m']-sum(v for _,v in previous)/len(previous)
    return result


def adjusted(p, record, model):
    if p<=0 or p>=1:
        return p
    raw = (record['level_m'],record['change_m'])
    z = math.log(p/(1-p)) + sum(w*(x-m)/s for x,m,s,w in zip(
        raw,model['means'],model['scales'],model['weights']))
    return round(1/(1+math.exp(-max(-28,min(z,28)))),5)


def apply(w, record, spec, provisional):
    p = w.get('probability')
    out = dict(**record,lead=w['lead'],baseline=p,candidate=None,applied=False)
    def finish(status):
        return dict(out,status=status)
    if p is None or w.get('status')!='ok':
        return finish('no_forecast')
    mode = w.get('mode')
    out.update(mode=mode,product=w.get('product',CCI))
    validation = (spec or {}).get('validation',{}).get(mode)
    if validation:
        out['validation'] = validation
    if not record['counts'][0] or day(record['window_end'])+DELAY-day(record['through'])>30:
        return finish('stale')
    if 'change_m' not in record:
        return finish('missing_window')
    if not spec:
        return finish('insufficient_history')
    if mode not in ('season','olci','atmosphere'):
        return finish('unsupported_mode')
    if not all(lo<=x<=hi for x,(lo,hi) in zip((record['level_m'],record['change_m']),spec['ranges'])):
        return finish('out_of_range')
    candidate = adjusted(p,record,spec)
    out.update(candidate=candidate,provisional=provisional)
    # NASA's near-real-time products have already passed track and uncertainty
    # screening in level_series. Preserve their revision flag on the issued estimate.
    if not (record['complete'] and validation and validation['passed']):
        return finish('experimental')
    if candidate == p:
        return finish('no_change')
    # Retain sensor provenance. A seasonal forecast with stage now has a dated input.
    if mode=='season':
        w['mode']='level'
        w['input_date']=record['through']
        w['input_age']=day(record['window_end'])+DELAY-day(record['through'])
    w['level_applied']=True
    w['level_provisional']=provisional
    w['probability_before_level']=p
    w['probability']=candidate
    w['method']={'season':'Seasonal frequency','olci':'Sentinel-3 OLCI',
                 'atmosphere':'Seasonal + NASA POWER'}[mode]+' + local water level'
    w['validation_before_level']=w.pop('validation',None)
    w['validation']=dict(n=validation['weeks'],lakes=1,positives=validation['events'],
                         brier=validation['brier'],auc=validation['auc'],ap=validation['ap'],
                         season_brier=validation['season_brier'],skill=validation['skill'],
                         rate=validation['events']/validation['weeks'])
    w['benchmark_before_level']=w.get('benchmark')
    w['benchmark']=w['validation']
    w['local_test']=None
    out['applied']=True
    return finish('applied')


def attach(result):
    if result.get('replay') or not level_series.FILE.exists():
        return
    key = str(result['lake_id'])
    meta = level_series.info(key)
    if not meta:
        return
    issue = day(result['issued'])
    values = level_series.series(key)
    sample_row = sample(values,meta['period_days'],issue)
    end, width = issue-DELAY, sample_row['window_days']
    preliminary = any(0 <= end-d-lag < width for d in level_series.provisional_days(key) for lag in (0,SHIFT))
    bundle = models().get(key,{}) if FILE.exists() else {}
    if (bundle.get('track'),bundle.get('datum'))!=(meta['track'],meta['datum']):
        bundle = {}
    windows=[]
    for w in result['windows']:
        spec = bundle.get(w.get('product',CCI),{}).get(str(w['lead']))
        windows.append(apply(w,sample_row,spec,preliminary))
    result['level_forecast']=dict(**{k:meta[k] for k in ('source','url','credit','track','datum','n',
        'first','last','provisional','limitations','period_days')},latest_m=meta['last_m'],windows=windows)


CSV_HEADER=['stage_source','stage_last','stage_window_through','stage_mean_m','stage_change_28d_m']+[
    k+str(h) for h in (14,30) for k in ('stage_status','p_without_stage','p_with_stage','stage_applied','stage_provisional')]


def csv_fields(item):
    rec=item.get('level_forecast')
    if not rec:
        return ['']*len(CSV_HEADER)
    w=rec['windows'][0]
    return [rec['source'],rec['last'],w.get('through'),*(round(w[k],6) if k in w else None for k in ('level_m','change_m')),
            *(v for r in rec['windows'] for v in (r['status'],r['baseline'],r['candidate'],int(r['applied']),r.get('provisional')))]
