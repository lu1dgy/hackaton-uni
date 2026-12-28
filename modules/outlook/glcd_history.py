"""Age-matched validation and controlled two-product test. Protocol in AlgaDoc-GLCD-history.md."""
import csv,json
import numpy as np
from .archive import day,iso,DATA,load
from .features import START,phase,bounds
from .forecast import read,archive
from .prepare import held
from .spatial import utc
from .secondary import source
from .field import save
from .modelfeatures import build,NAMES

def probabilities(a,t,h,cci=False):
    a=a[a[:,0]>=day('2002-01-01')]
    ref=a[a[:,0]<START]
    if len(ref)<60 or np.ptp(ref[:,0])<730:return
    p50,limit=np.percentile(ref[:,1],[50,80])
    if p50>=limit or limit<=0:return
    d=a[:,0];hit=(a[:,1]>limit).astype(float)
    phi=phase(d)
    if cci:phi=phi.astype(int)
    match=np.abs((phase(t+h+3)[:,None]-phi[None,:]+182.62125)%365.2425-182.62125)<=28
    ri=match[:,:len(ref)]
    n=ri.sum(axis=1)
    rate=ri@hit[:len(ref)]/np.maximum(n,1)
    def at(cutoff):
        included=match&(d>=START)&(d[None,:]<=cutoff[:,None])
        days=included.sum(axis=1)
        return (15*rate+included@hit)/(15+days),days
    old,m=at(t-1458)
    more,k=at(t-727)
    y,count=bounds(a,t,h)
    return (n>=12),old,more,k-m,count,(y>limit).astype(int),limit

def assess(a,coef=None):
    if not len(a):return {'n':0,'lakes':0,'blocks':0}
    i,t,geo,block,prior,x,y=a.T
    pred=x if coef is None else np.clip(prior+coef*x,0,1)
    loss=(pred-y)**2
    original=(prior-y)**2
    ids,j=np.unique(i,return_inverse=True)
    gain=np.bincount(j,weights=original-loss)/np.bincount(j)
    tiles,group=np.unique(block[np.unique(i,return_index=True)[1]],return_inverse=True)
    vals=np.bincount(group,weights=gain)/np.bincount(group)
    ci=np.random.default_rng(819).choice(vals,(2000,len(vals))).mean(axis=1)
    return dict(lakes=len(ids),n=len(i),blocks=len(tiles),brier=float(loss.mean()),
           baseline_brier=float(original.mean()),gain_ci95=np.percentile(ci,[2.5,97.5]).tolist(),
           issues=[iso(t.min()),iso(t.max())],changed=int(np.sum(np.abs(pred-prior)>1e-5)))

def run():
    z=source()
    now=day(str(utc()))
    result=dict(issued=iso(now),target_min_days=2,glcd_delay=727,cci_delay=1458,
          scope='Historical replay. Both products use their own 2002–2016 P80. Not a validation of current accuracy.')
    updates={}
    for h in [14,30]:
        tests=[];cross=[]
        observed=set()
        for key in sorted(z.namelist(),key=int):
            meta=read('lakes').get(key)or read('more-lakes').get(key)
            if not meta:continue
            lat,lon=meta[:2]
            tile=int((lat+90)//5)*100+int((lon+180)//5)
            a=np.frombuffer(z.read(key),'<f4').reshape(3,-1).T.astype(float)
            t=np.arange(day('2019-01-01'),day('2025-01-01')-h-6,7)
            origin=np.r_[t,now]
            g=probabilities(a,origin,h)
            if g is None:continue
            valid,base,new,delta,count,y,p80=g
            def add(parts,mask,p,x,label):
                if mask.any():
                    n=int(mask.sum())
                    parts.append(np.column_stack([np.full(n,int(key)),origin[mask],np.full(n,held(lat,lon)),np.full(n,tile),p[mask],x[mask],label[mask]]))
            add(tests,valid&(origin>=day('2023-01-01'))&(count>=2),base,new,y)
            if valid[-1]:
                # The live operational series has its own actual end date. Never add a fabricated day.
                active=build(a,meta,[now],h)
                assert active and active[1][0]
                p=float(active[0][0,NAMES.index('recent_season_p')])
                newer=a[(a[:,0]>=day('2023-01-01'))&(a[:,0]<=now-60)]
                ix=np.abs((phase(now+h+3)-phase(newer[:,0])+182.62125)%365.2425-182.62125)<=28
                current=newer[ix,0]
                capped=a[a[:,0]<day('2023-01-01')]
                old=build(capped,meta,[now],h)
                q=float(old[0][0,NAMES.index('recent_season_p')])
                observed.update((key,iso(d))for d in current)
                if not len(current):assert abs(q-p)<1e-8
                updates.setdefault(key,{})[str(h)]=dict(since_2023_days=len(current),
                  latest=iso(current[-1])if len(current)else None,season_before_2023=round(q,5),
                  season=round(p,5),p80=round(p80,5),last_archive_day=iso(a[-1,0]))
            if key not in archive().NameToInfo:continue
            c=probabilities(load(archive(),key),origin,h,True)
            if c is None:continue
            add(cross,valid&c[0]&(c[4]>=2)&(delta>0)&(origin+h+6<day('2023-01-01')),c[1],new-base,c[5])
        a=np.concatenate(tests);x=np.concatenate(cross)
        assert not set(a[a[:,2]==0,3])&set(a[a[:,2]==1,3])
        fit=x[(x[:,2]==0)&(x[:,1]+h+6<day('2020-01-01'))]
        dev=x[(x[:,2]==0)&(x[:,1]>=day('2020-01-01'))&(x[:,1]+h+6<day('2021-01-01'))]
        test=x[(x[:,2]==0)&(x[:,1]>=day('2021-01-01'))]
        geo=x[(x[:,2]==1)&(x[:,1]>=day('2021-01-01'))]
        assert not set(fit[:,3])&set(geo[:,3])
        b=float(fit[:,5]@(fit[:,6]-fit[:,4])/(10+fit[:,5]@fit[:,5]))
        trial={k:assess(v,b)for k,v in [('fit',fit),('development',dev),('test',test),('geographic',geo)]}
        gate=b>0 and all(v['lakes']>=20 and v['blocks']>=8 and v['brier']<v['baseline_brier'] for v in trial.values()) and trial['geographic']['gain_ci95'][0]>0
        live=[a[str(h)]for a in updates.values()if str(h)in a]
        result[str(h)]=dict(within_glcd=dict(all=assess(a),geographic=assess(a[a[:,2]==1])),
             cross_product=dict(coefficient=b,qualified=gate,enabled=False,**trial),
             catalogue=len(live),using_post2022=sum(r['since_2023_days']>0 for r in live),
             input_lake_days=len(observed),dates=len({d for k,d in observed}),
             changed=sum(r['season_before_2023']!=r['season'] for r in live))
        print(h,len(a),len(x),len(live),len(observed),b,gate)
    with (DATA/'AlgaDoc-GLCD-comparison.csv').open('w',encoding='utf-8-sig',newline='')as f:
        cw=csv.writer(f)
        cw.writerow(['HydroLAKES','issued','lead','target_product','p80_mg_m3','season_before_2023','season_through_2024','new_season_days','last_new_day_in_season','last_archive_day'])
        for i,values in sorted(updates.items(),key=lambda r:int(r[0])):
            for lead,v in values.items():
                cw.writerow([i,iso(now),lead,'GLCD250-MOD',v['p80'],v['season_before_2023'],v['season'],v['since_2023_days'],v['latest'],v['last_archive_day']])
    save('GLCD-updates',updates)
    (DATA/'AlgaDoc-GLCD-history.json').write_text(json.dumps(result,indent=1,allow_nan=False))
if __name__=='__main__':run()
