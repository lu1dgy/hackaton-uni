"""AlgaDoc independent scalar replay using actually truncated series and separate least squares."""
from pathlib import Path
import runpy
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-core.py'))).items()if not k.startswith('__')})
from statistics import median,mean
from math import log,exp,sin,cos,pi,remainder,log1p
def coverage():
    rr=list(raw_rows())
    cp=[r for r in rr if r['metric']=='chlorophyll']
    valid=[r for r in cp if chl(r)]
    aux=[r for r in rr if sdt(r)]
    assert all(r['license']=='CC BY 4.0' and not r.get('available_utc') for r in valid+aux)
    def details(seq):
        all_days=Counter((r['hylak_id'],r['station'],r['method'],r['date'])for r in seq)
        return dict(records=len(seq),station_days=len(all_days),n_repeated_days=sum(n>1 for n in all_days.values()),
                    days=len({r['date']for r in seq}),start=min(r['date']for r in seq),end=max(r['date']for r in seq),
                    stations=len({r['station']for r in seq}),lakes=len({r['hylak_id']for r in seq}))
    inventory=defaultdict(set);tight=defaultdict(set);exp_days=set();depth_set=set()
    for r in cp:
        k=tuple(r[f]for f in ('hylak_id','station','method'))
        d=day(r['date']);inventory[k].add(d)
        if r['station']=='EPFL:LeXPLORE':
            exp_days.add(d);depth_set.add(r['depth_top_m'])
        if r.get('station_kind')!='station_center_only' and r['date'].startswith('2026'):
            tight[k+tuple(r.get(f)for f in ('unit','sampling','depth_top_m','depth_bottom_m'))].add(d)
    support=lambda ds:[sum(d+h in ds for d in ds)for h in (1,2,3)]
    short=[dict(key=k,counts=support(ds),dates=[iso(d)for d in sorted(ds)if d+1 in ds])for k,ds in tight.items()if sum(support(ds))]
    long=sum(len(ds)>=15 and min(ds)<day('2025-01-01')<=max(ds)for ds in inventory.values())
    assert long==143
    years=[r for r in cp if r['date'][:4]=='2026']
    assert {r['country'] for r in years}=={'Finland'}
    return dict(python=sys.version.split()[0],numpy=np.__version__,archive=pinned,all_rows=len(rr),chl=len(cp),sdt=sum(r['metric']=='secchi'for r in rr),
                broad_series_15=long,chl_2026=len(years),finland_station_2026=sum(base(r)for r in years),finland_station=sum(base(r)for r in cp),
                by_code={str(k):details([r for r in valid if CODES[r['method']]==k])for k in METHODS},disk=details(aux),
                common_stations=len(set(sid(r) for r in valid if CODES[r['method']]==640)&set(sid(r)for r in valid if CODES[r['method']]==521)),
                seen_range=[min(r['observed_by_utc']for r in valid+aux),max(r['observed_by_utc']for r in valid+aux)],
                published_times=sum(bool(r.get('available_utc'))for r in valid+aux),epfl=dict(days=len(exp_days),depths=len(depth_set),counts=support(exp_days)),short_2026=short)
def scalar(g,d,h,lag):
    # Truncate first. The rest of the calculation cannot read any future value.
    w=g['water'][g['water'][:,0]<=d-lag].tolist()
    s=g['disk'][g['disk'][:,0]<=d-lag].tolist()
    match=lambda seq:[v for t,v,*_ in seq if d+h-t>180 and abs(remainder(d+h-t,365.2425))<=60]
    vals=[v for t,v,*_ in w]
    assert len(vals)>=3 and w[-1][0]-w[0][0]>=60 and match(w)
    med=median(vals);season=median(match(w));last=vals[-1];age=d-w[-1][0]
    theta=(d+h+1)/365.2425*2*pi
    x=[log(med),log(season/med),log(last/med),log(last/med)*exp(-age/60),
       mean(map(log,vals[-3:]))-log(med),log1p(age),log1p(len(vals)),sin(theta),cos(theta)]
    sd=-1
    if s and d-s[-1][0]<=365:
        sd=s[-1][0];m=median([v for _,v,*_ in s])
        x.extend([log(m),log(s[-1][1]/m)*exp(-(d-sd)/60),log(median(match(s))/m)if match(s)else np.nan])
    else:x.extend([np.nan]*3)
    assert not any(r[2]<d for r in w+s)
    return np.array(x),[g['lake'],g['station'],d,w[-1][0],sd,len(w),len(match(w)),med,season,last]
def direct(x,w,m):
    total=w['intercept']
    for v,b,scale,coef in zip(x,w['center'],w['scale'],w['weights']):
        if math.isfinite(v):total+=coef*min(3.,max(-3.,(v-b)/scale))
    return m*exp(total)
def score(v,ids):
    seq=defaultdict(list)
    for s,e in zip(ids,v):seq[s].append(e)
    return mean(mean(a)for a in seq.values())
def check_development(code,h,groups,dev,win,trials):
    name=f'{code}_{h}'
    xx={}
    for part in ('train','dev'):
        a=dev[name+'_'+part];xx[part]=[]
        for row in a:
            i,st,d=map(int,row[:3]);g=groups[code,i,st]
            assert g['split']=='time'and bounds(part)[0]<=d<d+h<=bounds(part)[1]
            x,meta=scalar(g,d,h,14)
            label=g['water'][g['water'][:,0]==d+h,1].item()
            est=direct(x,win[win['winner']],meta[7])
            assert np.allclose(row,meta+[label,est],atol=1e-10,rtol=1e-11)
            xx[part].append(x)
    a=dev[name+'_train'];b=dev[name+'_dev']
    freq=Counter(a[:,1]);sw=np.array([(len(freq)*freq[s])**-.5 for s in a[:,1]])
    ranking=[]
    for key,w in trials.items():
        k=len(w['weights']);z=np.array(xx['train'])[:,:k]
        centers=[];scales=[]
        for col in z.T:
            ok=~np.isnan(col);u=np.average(col[ok],weights=sw[ok]**2)
            centers.append(u);scales.append(max(.05,np.sqrt(np.average((col[ok]-u)**2,weights=sw[ok]**2))))
        assert np.allclose(w['center'],centers) and np.allclose(w['scale'],scales)
        z=np.nan_to_num(np.clip((z-centers)/scales,-3,3))
        A=np.vstack([np.c_[sw,sw[:,None]*z],np.c_[np.zeros(k),np.identity(k)*np.sqrt(w['penalty'])]])
        y=np.r_[np.log(a[:,10]/a[:,7])*sw,np.zeros(k)]
        solution=np.linalg.lstsq(A,y,rcond=None)[0]
        assert np.allclose(solution,[w['intercept']]+w['weights'],atol=2e-11,rtol=1e-11)
        err=[abs(log(direct(x,w,r[7])/r[10]))for x,r in zip(xx['dev'],b)]
        ranking.append((score(err,b[:,1]),k,-w['penalty'],key))
    assert win['winner']==trials[min(ranking)[3]]['arm']
    for arm in ('history','secchi'):
        assert win[arm]==trials[min(r for r in ranking if trials[r[3]]['arm']==arm)[3]]
    return len(a)+len(b)
def verify():
    predicted()
    assert obj('scored')['predicted']==sha(file('predicted.json'))
    for k,v in obj('scored')['files'].items():assert sha(file(k))==v
    r=coverage()
    data=load(bounds('test')[1])
    for field in ('station','lake','block'):
        assert not ({g[field]for g in data.values()if g['split']=='time'}&{g[field]for g in data.values()if g['split']=='geo'})
    r['territory_overlap_removed']={str(code):sum(len(g['water'][g['water'][:,0]>=bounds('test')[0]])for g in data.values()if g['split']=='overlap'and g['method']==code)for code in METHODS}
    dev=np.load(file('development.npz'),allow_pickle=False)
    pairs=np.load(file('pairs.npz'),allow_pickle=False)
    predictions=np.load(file('forecasts.npz'),allow_pickle=False)
    ndev=ntest=ncalls=0;maximum=0.;counts={}
    metrics=csvrows('metrics')
    for code in METHODS:
        for h in (14,30):
            name=f'{code}_{h}';w=obj('weights')['models'][name]
            ndev+=check_development(code,h,data,dev,w,obj('trials')[name])
            for lag in (14,30):
                arr=predictions[name+'_'+str(lag)].view(np.recarray)
                assert np.all(arr.issue-lag>=arr.latest) and np.all(arr.issue-lag>=arr.diskday)
                assert np.all(np.isin(arr.issue,grid('test',h)))
                ncalls+=len(arr)
                for split in ('time','geo'):
                    key=f'{code}_{h}_{lag}_{split}'
                    b=pairs[key].view(np.recarray)
                    expected={(int(id),int(d))for id,d in zip(arr.station,arr.issue)}
                    obs={(g['station'],int(t)-h)for g in data.values()if g['method']==code and g['split']==split for t in g['water'][:,0]}
                    assert expected&obs==set(zip(b.station,b.issue))
                    for row in b:
                        ntest+=1
                        g=data[code,row.lake,row.station]
                        d=int(row.issue);t=d+h
                        x,m=scalar(g,d,h,lag)
                        assert m==[row[k]for k in ('lake','station','issue','latest','diskday','n','n_season','median','seasonal','last')]
                        water=g['water'];v=water[water[:,0]==t][0]
                        assert v[1]==row.observed and v[3]==row.reps and not row.confirmed
                        assert row.is_next==(min(water[water[:,0]>=d,0])==t)
                        for arm in ('history','secchi'):
                            delta=abs(direct(x,w[arm],m[7])-row[arm])
                            maximum=max(maximum,float(delta))
                            assert delta<1e-9
                        assert row.winner==row[w['winner']]
                    if lag==14:
                        for q in metrics:
                            if (int(q['method']),int(q['lead']),q['split'],q['subset'])!=(code,h,split,'exact'):continue
                            e=b[q['arm']]-b.observed
                            err=abs(np.log(b[q['arm']]/b.observed))
                            assert abs(score(err,b.station)-float(q['station_mae_log']))<1e-11
                            assert abs(np.mean(abs(e))-float(q['mae_ug_l']))<1e-11
                            assert abs(score(err,b.lake)-float(q['lake_mae_log']))<1e-11
    for h in (14,30):
        def combine(lag):return np.concatenate([pairs[f'{code}_{h}_{lag}_{split}']for code in METHODS for split in ('time','geo')]).view(np.recarray)
        rows=combine(14)
        counts[str(h)]={}
        for sub,rw in [('exact',rows),('next',rows[rows.is_next]),('lag30',combine(30))]:
            counts[str(h)][sub]=dict(pairs=len(rw),stations=len(set(rw.station)),lakes=len(set(rw.lake)),days=len(set(rw.issue)),
                begin=iso(min(rw.issue)+h),end=iso(max(rw.issue)+h),confirmed=int(rw.confirmed.sum()),disk=int((rw.diskday>=0).sum()),
                recent_30=int((rw.issue-rw.latest<=30).sum()),age_median=float(np.median(rw.issue-rw.latest)))
    files={p.name:sha(p)for p in sorted(here.glob('AlgaDoc-*'))if p.name not in ('AlgaDoc-verification.json','AlgaDoc-handoff.md')}
    out=dict(source=r,independent_log_and_weight_checks=True,counts=counts,development=ndev,test_including_sensitivity=ntest,
             daily_predictions_including_sensitivity=ncalls,max_scalar_difference=maximum,files=files)
    write('verification',out)
    print('Independent replay OK',ndev,ntest,ncalls,'max delta',maximum)
if __name__=='__main__':verify()
