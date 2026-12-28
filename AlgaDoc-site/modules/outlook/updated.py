"""Same feature transformations used in operational predictions and paired-sensor tests."""
import math
from .archive import day
MIN_AGE={'olci':3,'aqua':9,'glcd':3}
MAX_AGE=30

def logit(p):
    p=max(.01,min(.99,float(p)))
    return math.log(p/(1-p))
def clip(x,r=3):
    return min(r,max(-r,float(x)))
def vector(sensor,features,age,mean,sd,tsm=None):
    """Model the new instrument on its own scale. No conversion of TSM to NTU."""
    f=features
    b=logit(f['recent_season_rate'])
    base=[b,logit(f['season_rate'])-b,logit(f['recent_years_rate'])-b]
    if sensor=='aqua':
        delta=clip((mean-f['recent_season_temp'])/6)
        signal=[delta,clip((mean-15)/12),clip(sd/3),delta*(age-19)/11]
    else:
        ratio=clip(math.log((mean+.1)/(f['reference_p80']+.1)))
        signal=[ratio,clip(math.log(mean+.1)/2),clip(sd/(mean+.1)),ratio*(age-16)/14]
        if sensor=='olci':signal.append(clip(math.log(tsm+.1)/2))
    return base+signal

def infer(spec,x):
    z=spec['intercept']+sum(v*w for v,w in zip(x,spec['weights']))
    return 1/(1+math.exp(-max(-28,min(28,z))))
def eligibility(source,when,entry):
    if not entry:return 'no_observation'
    age=when-day(entry[0])
    if age<MIN_AGE[source]:return 'within_processing_delay'
    if age>MAX_AGE:return 'older_than_30_days'
    if source!='glcd' and (entry[1]<3 or entry[1]<.25*entry[2]):return 'low_coverage'
    if source=='aqua' and not -2<=entry[3]<=45:return 'temperature_range'
    if source=='olci' and not .01<=entry[3]<=300:return 'optical_range'
    return 'ok'

def current(sensor,when,record):
    history=record.get('tail',[]) or ([record['latest']] if 'latest' in record else [])
    for row in reversed(history):
        if eligibility(sensor,when,row)=='ok':return row
    return None

def olci_comparison(when,record,read_history):
    """Compare screened OLCI sample means only. Different dates may sample different cells."""
    from datetime import date
    from statistics import median
    latest=record.get('latest')
    if not latest or not 0<=when-day(latest[0])<=MAX_AGE:return None
    context=dict(latest_check=eligibility('olci',when,latest),unit='mg/m³',
                 product='Sentinel-3 OLCI CHL_NN',matched_cells=False,comparison_enters_forecast=False)
    chosen=current('olci',when,record)
    if not chosen:return context
    def point(row):
        return dict(date=row[0],valid=row[1],total=row[2],mean=row[3],sd=row[4],
                    scene=row[9] if len(row)>9 else None)
    context['screened']=point(chosen)
    anchor=date.fromisoformat(chosen[0])
    # A live observation may have better coverage than an archived row on the same date.
    rows={}
    for row in [*read_history(),*record.get('tail',[])]:
        if row[0]>=chosen[0] or row[0]<'2023-01-01' or row[2]!=chosen[2]:continue
        if not .01<=row[3]<=300 or not max(3,.25*row[2])<=row[1]<=row[2]:continue
        if row[0] not in rows or rows[row[0]][1]<row[1]:rows[row[0]]=row
    if rows:
        prior=rows[max(rows)]
        elapsed=day(chosen[0])-day(prior[0])
        if elapsed<=14:
            context.update(previous=point(prior),elapsed_days=elapsed,
                           change_per_day=round((chosen[3]-prior[3])/elapsed,6))
    seasons=[]
    for offset in range(1,4):
        try:center=anchor.replace(year=anchor.year-offset)
        except ValueError:center=anchor.replace(year=anchor.year-offset,day=28)
        subset=sorted(k for k in rows if abs((date.fromisoformat(k)-center).days)<=30)
        if subset:
            seasons.append(dict(center=center.isoformat(),dates=subset,median=median(rows[k][3] for k in subset)))
    context['reference']=seasons
    # Equal weight per season. This is a descriptive difference, with no classification threshold.
    if len(seasons)>=2 and sum(len(v['dates']) for v in seasons)>=4:
        baseline=median(v['median'] for v in seasons)
        context.update(reference_median=round(baseline,6),difference=round(chosen[3]-baseline,6))
    return context

def apply(transfer,obs,features,when,window):
    """No selection on predicted risk. Use the eligible source ranked first on development data."""
    h=str(window['lead'])
    tests=transfer.get(h,{})
    candidates=[]
    audit={}
    for source in ('aqua','olci','glcd'):
        record=obs.get(source,{})
        row=current(source,when,record)
        check=eligibility(source,when,row or record.get('latest'))
        spec=tests.get(source)
        if check=='ok':
            if not spec or not spec.get('weights'):check='insufficient_training'
            else:
                age=when-day(row[0])
                x=vector(source,features,age,row[3],row[4],row[6] if source=='olci' else None)
                if spec['enabled']:
                    p=infer(spec,x)
                    candidates.append((spec['priority'],source,row,p,spec))
                    check='eligible'
                else:check='insufficient_validation'
        audit[source]=check
    window['sensor_checks']=audit
    if not candidates:return
    _,source,row,p,spec=max(candidates)
    window.update(season_probability=window['probability'],mode=source,probability=round(p,5),
                  input_date=row[0],input_age=when-day(row[0]),input_n=row[1],input_mean=row[3],
                  sensor_test=spec['test'],control_brier=spec['test']['control_brier'],
                  validation=spec['test'],benchmark=spec['test'],local_test=None)
