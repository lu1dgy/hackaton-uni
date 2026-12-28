"""Independent, row-level replay of AlgaDoc on the locked history, including exact source truncation."""
from pathlib import Path
import runpy
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-data.py'))).items() if not k.startswith('__')})
import types
def pinned_modules():
    name='AlgaDoc_read_only'
    sys.modules[name]=types.ModuleType(name)
    sys.modules[name].__path__=[]
    result={}
    for k in ('sources','archive','features','prepare'):
        mod=types.ModuleType(name+'.'+k)
        path='code/'+k+'.py'
        mod.__file__=str(tmp/path)
        mod.__package__=name
        sys.modules[mod.__name__]=mod
        exec(compile(pinned(path),mod.__file__,'exec'),mod.__dict__)
        result[k]=mod
    return result
def seasonal(d):return ((d+1)%365.2425).astype(int)
def support(value,angles):
    theta=((int(value)+1)%365.2425)
    dist=np.abs(angles-theta)
    return np.minimum(dist,365.2425-dist)<=28
class Audit:
    # Independent algebra: odds product in place of logarithms, chronological prefix sums
    # restricted to available days. No calls to the candidate in this reference.
    def __init__(self,history):
        orig=history[history[:,0]<=refend]
        self.p80=float(np.quantile(orig[:,1],.80))
        self.old=orig[orig[:,0]<day('2016-01-01')]
        self.oldphase=seasonal(self.old[:,0])
        self.oldhit=self.old[:,1]>self.p80
        recent=history[history[:,0]>=day('2016-01-01')]
        self.new=recent[:,0].astype(int)
        self.newangle=seasonal(self.new)
        self.newhit=(recent[:,1]>self.p80).astype(float)
        self.exp=np.array([self.prior(d)for d in self.new])
    def prior(self,d):
        eligible=support(d,self.oldphase)
        return (np.count_nonzero(self.oldhit&eligible)+2)/(np.count_nonzero(eligible)+10)
    def row(self,t,h,cut):
        j=self.new.searchsorted(cut,side='right')
        ix=support(t+h+3,self.newangle[:j])
        y=self.newhit[:j]
        w=0.5**((cut-self.new[:j])/1458.)
        q=self.prior(t+h+3)
        if (~ix).any():
            wn=w[~ix]
            expected=np.average(self.exp[:j][~ix],weights=wn)
            pseudo=15*expected
            updated=(wn.dot(y[~ix])+pseudo)/(wn.sum()+15)
            positive=q*updated*(1-expected)
            negative=(1-q)*(1-updated)*expected
            q=positive/(positive+negative)
        ws=w[ix]
        return float((15*q+ws.dot(y[ix]))/(15+ws.sum()))
def direct_labels(s,t,h):
    values=s[(s[:,0]>=t+h)&(s[:,0]<=t+h+6),1]
    return (len(values),np.median(values)if len(values)else None)
def rows_for_lead(h,mods,forecasts,labels,ties):
    impl=mods['features']
    archive=mods['archive']
    always=mods['prepare']
    roll_idx=impl.NAMES.index('recent_season_rate')
    raw=source('candidate')
    calc=raw['estimate']
    batch=raw['batch']
    p=forecasts['d1458_'+str(h)].view(np.recarray)
    alt=forecasts['fixed_'+str(h)].view(np.recarray)
    actual=labels['CCI'+str(h)].view(np.recarray)
    t=np.r_[dates(h),anniversary]
    c=freeze(t)
    assert np.array_equal(p.ok,alt.ok) and np.array_equal(p.ok,actual.ok)
    checked=checked_fixed=direct=seen=observed=one=ann=eligible_lakes=0
    regions=[set(),set()]
    for j,i in enumerate(ids):
        history=archive.load(water,i)
        assert np.array_equal(history[:,:2],read(i,day('2022-12-31')))
        lat,lon=meta[str(i)][:2]
        assert always.held(lat,lon)==p.held[j,0]
        regions[int(p.held[j,0])].add(int(p.tile[j,0]))
        if len(history):
            values,freq=impl.bounds(history,t,h)
            assert np.array_equal(freq,actual.n[j])
            assert np.array_equal(values[freq>0],actual.median[j,freq>0])
        else:assert not actual.n[j].any()
        # Check every missing-forecast decision against the canonical feature builder.
        first=history[history[:,0]<=refend]
        static=impl.build(first,[lat,lon],t,h)
        if static is None:
            assert not p.ok[j].any() and not alt.ok[j].any()
            continue
        assert np.array_equal(static[1],p.ok[j])
        assert np.array_equal(static[3],p.nref[j])
        assert np.all(static[2]==p.p80[j])
        if not p.ok[j].any():continue
        eligible_lakes+=1
        local=Audit(history[history[:,0]<=max(c)])
        assert local.p80==static[2]
        # Fixed-year arms share an exact physical cutoff. Compute by year to avoid a repeated archive pass.
        for cutoff in np.unique(c):
            sel=c==cutoff
            truncated=history[history[:,0]<=cutoff]
            v=impl.build(truncated,[lat,lon],t[sel],h)
            assert np.array_equal(v[1],alt.ok[j,sel])
            ref=np.array([round(float(q),5) for q in v[0][:,roll_idx]])
            assert np.array_equal(ref[v[1]],alt.rolling[j,sel][v[1]])
            ind=batch(truncated,t[sel],h,product='Lakes_cci',limits=c[sel])
            assert np.array_equal(ind['probability'],alt.probability[j,sel],equal_nan=True)
        for col in np.flatnonzero(p.ok[j]):
            origin=int(t[col])
            stop=origin-GAP
            # Rebuild the control using the exact frozen implementation with a truncated lake archive.
            z=history[:history[:,0].searchsorted(stop,'right')]
            assert z[-1,0]<=stop and z[-1,0]==origin-p.age[j,col] and stop<origin<origin+h
            v=impl.build(z,[lat,lon],[origin],h)
            assert v[1][0] and v[3][0]==p.nref[j,col] and v[2]==p.p80[j,col]
            assert round(float(v[0][0,roll_idx]),5)==p.rolling[j,col]
            # Single-issue call, the independently derived probability and batch must agree.
            q=calc(z,origin,h,product='Lakes_cci')
            assert q['probability']==p.probability[j,col] and q['rolling']==p.rolling[j,col]
            assert q['age']==p.age[j,col] and q['season_days']==p.season_days[j,col]
            for key,limit,value in [('d1458',stop,p),('fixed',int(c[col]),alt)]:
                raw_probability=local.row(origin,h,limit)
                frozen=float(value.probability[j,col])
                if round(raw_probability,5)!=frozen:
                    # At an exact half step, the logit round-trip may land one ulp below
                    # or above the analytical value. Require the value to be on that boundary.
                    assert abs(abs(raw_probability-frozen)-.000005)<5e-15,(i,h,origin,key,raw_probability,frozen)
                    ties.append(dict(hydrolakes=i,lead=h,history=key,issue=iso(origin),exact_algebra=raw_probability,
                                     locked_prediction=frozen,alternative_rounded=round(raw_probability,5),
                                     target_days=int(actual.n[j,col]),available_new_days=int(local.new.searchsorted(limit,'right'))))
            checked+=1;checked_fixed+=1;direct+=1
            n,median=direct_labels(history,origin,h)
            assert n==actual.n[j,col]
            if n:
                assert median==actual.median[j,col]
                assert (median>local.p80)==actual.event[j,col]
            else:assert actual.event[j,col]==-1
            if col==len(t)-1:ann+=1
            else:
                seen+=int(n>0);one+=int(n==1);observed+=int(n>=2)
    assert not regions[0]&regions[1]
    assert checked==int(p.ok.sum()) and checked_fixed==int(alt.ok.sum())
    return dict(lead=h,ids=len(ids),ids_with_forecast=eligible_lakes,all_weekly=int(p.ok[:,:-1].sum()),anniversary=ann,
                all_singleton_control=checked,all_singleton_candidate=direct,alternative_formula=checked+checked_fixed,
                canonical_labels_checked=len(ids)*len(t),weekly_seen=seen,weekly_single=one,weekly_strict=observed)
def run():
    locked();check_prior()
    stamp=json.loads(file('prediction-manifest.json').read_text())
    assert stamp['sha256']==sha(file('predictions.npz'))
    mods=pinned_modules()
    out=[];ties=[]
    with np.load(file('predictions.npz'),allow_pickle=False) as forecasts,np.load(ev/'AlgaDoc-calendar.npz',allow_pickle=False)as labels:
        for h in (14,30):
            audit=rows_for_lead(h,mods,forecasts,labels,ties)
            out.append(audit)
            print('Checked',audit,flush=True)
    if ties:table('rounding',ties)
    write('independent',dict(rounded_half_steps=len(ties),half_steps_on_verified=sum(x['target_days']>=2 for x in ties),method=sha(file('independent.py')),seal=stamp['seal'],
                             forecasts=stamp['sha256'],audit=out))
if __name__=='__main__':run()
