"""Weekly water-property predictions with a physical-unit, product-specific target."""
import numpy as np,math
from .archive import day,iso
from .features import phase
from .updated import current
TARGETS={'temperature':('aqua',2,'°C'),'chlorophyll':('olci',1,'mg/m³'),'turbidity':('olci',3,'NTU')}

def climatology(a,cutoff,center):
    # A forecast uses only historical observations at least 60 days old.
    # A circular season excludes other months and handles leap days uniformly.
    k=(a[:,0]<=cutoff-60)&(np.abs((phase(a[:,0])-phase(center)+182.62125)%365.2425-182.62125)<=18)
    if k.sum()<10:return
    values=a[k]
    if np.ptp(values[:,0])<365:return
    return np.median(values[:,1:4],axis=0)

def features(variable,sampled,expected,observed,age):
    """Predict deviations from a matched seasonal median. No 1:1 conversion between products."""
    source,col,unit=TARGETS[variable]
    level=expected[col-1]
    if source=='aqua':
        # Reference is centred on the midpoint of the composite, not the forecast week.
        dif=(sampled[3]-observed[1])/5
        dur=(age-18)/12
        signals=[dif,dif*dur,dif*(observed[1]-15)/15,sampled[4]/3]
        base=[1,(expected[1]-15)/15,(expected[1]-observed[1])/10,dur]
    else:
        x=math.log((sampled[3]+.1)/(observed[0]+.1))
        z=math.log((sampled[6]+.1)/(observed[2]+.1))
        dur=(age-16)/14
        signals=[x,z,x*dur,z*dur,sampled[4]/(sampled[3]+.1)]
        base=[1,math.log(level+.1)/3,(observed[1]-15)/15,dur]
    return np.clip(np.array(base+signals,float),-4,4),float(level)

def predict(variable,predictors,base,w):
    r=np.asarray(predictors)@np.array(w)
    if variable=='temperature':return np.clip(base+r,-2,45)
    return np.maximum(0,(base+.1)*np.exp(np.clip(r,-3,3))-.1)

def operational(a,when,obs,outcomes,models):
    from .updated import current
    if len(a)<60:return
    for w in outcomes:
        h=w['lead']
        expected=climatology(a,when,when+h+3)
        if expected is None:continue
        inputs={}
        for variable,(source,col,unit) in TARGETS.items():
            signal=current(source,when,obs.get(source,{}))
            if not signal:continue
            t=day(signal[0])
            if source not in inputs:
                inputs[source]=climatology(a,when,t-(3 if source=='aqua' else 0))
            old=inputs[source]
            if old is None:continue
            model=models.get(variable+str(h),{})
            if not model.get('enabled'):continue
            x,base=features(variable,signal,expected,old,when-t)
            value=predict(variable,x,base,model['weights'])
            gap=model['q80']
            low=max(-2 if source=='aqua' else 0,value-gap)
            hi=value+gap
            if source=='aqua':hi=min(45,hi)
            w.setdefault('water_forecasts',{})[variable]=dict(unit=unit,value=round(float(value),3),seasonal_median=round(float(base),3),
                    input_date=signal[0],source=source,input_n=signal[1],interval80=[round(float(low),3),round(float(hi),3)],
                    test=model['test'],geographic_test=model.get('geographic'),target='Weekly median of available Lakes_cci daily means')
