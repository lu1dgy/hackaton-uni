"""Join signed predictions to outcomes only after training and prediction are frozen."""
from pathlib import Path
import runpy
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-data.py'))).items()if not k.startswith('__')})
met=source('metrics')
def truth(a,h):
    n=np.zeros(a.shape,dtype=np.int8)
    event=np.full(a.shape,-1,dtype=np.int8)
    for j,i in enumerate(a.id[:,0]):
        t=a.issue[j].astype(int)
        data=read(int(i),max(t+h+6))
        med,count=outcomes(data,t,h)
        n[j]=count
        eligible=(count>0)&a.ok[j]
        event[j,eligible]=(med[eligible]>a.p80[j,eligible]).astype(int)
    return n,event
def masks(a,h,tag,prior,n,event):
    t=a.issue[0].astype(int)
    anyrow=np.ones(a.shape,bool)
    if tag=='validation':
        assert not a.held.any()and max(t+h+6)<day('2023-01-01')
        return [('validation',anyrow)]
    ref=prior[('NEW' if tag=='external'else 'GLCD')+str(h)].view(np.recarray)
    ref=ref[:,-1:]if tag=='dec28'else ref[:,:-1]
    for name in ('id','held','tile','issue','lead','ok'):
        assert np.array_equal(ref[name],a[name]),(h,tag,name)
    assert np.array_equal(event,ref.event) and np.array_equal(n,ref.n)
    assert np.array_equal(ref.p80,a.p80,equal_nan=True)
    if tag=='external':return [('external',anyrow)]
    return [('time',~a.held),('geo',a.held),('all',anyrow),('primary',ref.route),('primary_geo',ref.route&a.held)]
def periods(a,tag,n):
    t=a.issue[0].astype(int)
    if tag=='dec28':return [('dec28',np.ones(a.shape,bool))]
    d=np.abs((t+1)%365.2425-(today+1)%365.2425)
    m=dict(all=np.ones(a.shape,bool),issue_phase28=np.minimum(d,365.2425-d)<=28,
           issue_decjan=np.array([date(v).month in (1,12)for v in t]))
    if tag!='validation':
        m['year2023']=t<day('2024-01-01')
        m['year2024']=~m['year2023']
        assert np.all(t[52:]-t[:-52]==364)
        # The 2023 grid has two 52-week-separated Sundays both in 2023. Filter them explicitly.
        left=np.flatnonzero(m['year2023'][:-52]&m['year2024'][52:])
        right=left+52
        pair=a.ok[:,left]&a.ok[:,right]&(n[:,left]>=2)&(n[:,right]>=2)
        for label,cols in [('paired2023',left),('paired2024',right)]:
            z=np.zeros(a.shape,bool);z[:,cols]=pair;m[label]=z
    return list(m.items())
def bin_rows(y,p,ids,h,subset,period,name):
    for j in range(10):
        m=(p>=j/10)&((p<(j+1)/10)|(j==9))
        yield dict(lead=h,split=subset,period=period,arm=name,lower=j/10,upper=(j+1)/10,
            n=int(m.sum()),lakes=len(np.unique(ids[m])),positives=int(y[m].sum()),
            mean_p=met['mean'](p[m]),rate=met['mean'](y[m]))
def report(a,tag,h,prior,rows,calibration):
    n,event=truth(a,h)
    for subset,panel in masks(a,h,tag,prior,n,event):
        for period,selector in periods(a,tag,n):
            if period.startswith('paired') and subset not in ('time','geo','all','external'):continue
            pool=panel&selector
            if subset.startswith('primary') and period.startswith('paired'):continue
            active=pool&a.ok
            for md in ([2,1,3] if period=='all'else [2]):
                keep=active&(n>=md)
                b=a[keep];y=event[keep].astype(float)
                assert np.all(y>=0)
                if not len(b)and subset in ('time','geo','validation')and period=='all':raise ValueError('Missing core outcomes')
                # For primary cohorts panel is already the product-routing mask.
                base=dict(lead=h,split=subset,period=period,min_days=md,
                           expected=int(pool.sum()),available=int(active.sum()),unobserved=int((active&(n==0)).sum()),
                           too_few_days=int((active&(n>0)&(n<md)).sum()),verified=len(b),ids=len(np.unique(b.id)),
                           blocks=len(np.unique(b.tile)),dates=len(np.unique(b.issue)),positives=int(y.sum()),rate=met['mean'](y))
                assert base['verified']+base['unobserved']+base['too_few_days']==base['available']
                arm_list=['full']
                if md==2 and period in ('all','year2023','year2024','issue_phase28')and subset!='primary_geo':
                    arm_list+=['calibration','season']
                    if tag!='validation':arm_list+=['fixed2020']
                if md==2 and period in ('all','issue_phase28','year2023','year2024'):
                    calibration.extend(bin_rows(y,b.rolling,b.id,h,subset,period,'rolling'))
                for arm in arm_list:
                    p=b[arm]
                    assert np.all(np.isfinite(p))
                    boot=md==2 and (arm=='full'or period=='all')
                    result=met['evaluate'](y,b.rolling,p,b.id,b.tile,boot)
                    rows.append(dict(**base,arm=arm,**result))
                    if md==2 and period in ('all','issue_phase28','year2023','year2024'):
                        calibration.extend(bin_rows(y,p,b.id,h,subset,period,arm))
def gate(rows,h):
    m={(r['split'],r['period']):r for r in rows if r['lead']==h and r['arm']=='full'and r['min_days']==2}
    reasons=[]
    for group in ('validation','time','geo'):
        main=m[group,'all']
        if main['ids']<20 or main['blocks']<8:reasons.append(group+'_coverage')
        for key in ('gain_brier','equal_lake_gain'):
            if (main[key] or 0)<=0:reasons.append(group+'_'+key)
        if group=='validation':continue
        for key in ('gain_auc','gain_ece'):
            if main[key] is None or main[key]<0:reasons.append(group+'_'+key)
        for yr in ('year2023','year2024'):
            yrrow=m[group,yr]
            if yrrow['ids']<20 or yrrow['blocks']<8:reasons.append(group+'_'+yr+'_coverage')
            if (yrrow['gain_brier']or 0)<=0:reasons.append(group+'_'+yr+'_gain_brier')
        season=m[group,'issue_phase28']
        if season['ids']<15:reasons.append(group+'_season_ids')
        if (season['gain_brier']or 0)<=0:reasons.append(group+'_season_gain_brier')
    for key in ('gain_brier_lo','equal_tile_gain_lo'):
        if (m['geo','all'][key]or 0)<=0:reasons.append('geo_'+key)
    return dict(lead=h,retrospective_pass=not reasons,failed=reasons,enabled=False)
def run():
    frozen()
    assert sha(ev/'AlgaDoc-calendar.npz')=='2f1f08f6c5f255e8f92dc707a37ca547a6ddd60aea8cc2806ff459ed9ecbf63c'
    rows=[];bins=[]
    with np.load(file('forecasts.npz'),allow_pickle=False) as f,np.load(ev/'AlgaDoc-calendar.npz',allow_pickle=False)as old:
        for h in (14,30):
            for tag in ('validation','test','external','dec28'):
                a=f[tag+str(h)].view(np.recarray)
                report(a,tag,h,old,rows,bins)
                print('Evaluated',tag,h,len(rows),flush=True)
    table('metrics',rows);table('calibration',bins)
    choice=[gate(rows,h)for h in (14,30)]
    write('decision',dict(enabled=False,gates=choice,source_release='2026-10-02',product=PRODUCT,
            issue=iso(today),lag=GAP,scope='Retrospective only. No live outcome verification.',
            predictions=sha(file('forecasts.npz')),weights=sha(file('weights.json')),seal=sha(file('seal.json'))))
    print(choice)
if __name__=='__main__':run()
