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
