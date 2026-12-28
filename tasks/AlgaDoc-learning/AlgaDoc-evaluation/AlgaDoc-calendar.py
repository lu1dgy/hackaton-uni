"""Independent same-product, no-fit replays for AlgaDoc. Dates are UTC integer days."""
import csv,datetime as dt,io,zipfile,math,gzip,hashlib,os,runpy,json,types,sys
from pathlib import Path
import numpy as np
F=runpy.run_path(str(Path(__file__).with_name('AlgaDoc-freeze.py')))
here,tmp,text,write=[F[k] for k in ('here','tmp','text','write')]
src=F['verify']()
z=zipfile.ZipFile(F['snap'])
def obj(k):
    b=z.read(k)
    return json.loads(gzip.decompress(b) if k.endswith('.gz') else b)
def archive(k):return zipfile.ZipFile(io.BytesIO(z.read(k+'.zip')))
water,glcd,measurements=[archive(k) for k in ('water','GLCD','measurements')]
catalog={int(r['hydrolakes']):r for r in csv.DictReader(io.StringIO(z.read('outlook.csv').decode('utf-8-sig')))}
meta={int(i):v for i,v in (obj('batch-geo.json')|obj('more-lakes.json.gz')|obj('lakes.json')).items()}
I={'CCI':sorted(map(int,obj('lakes.json'))),'GLCD':sorted(map(int,glcd.namelist())),'NEW':list(range(1001,1101))}
names={'CCI':'Lakes_cci','GLCD':'GLCD250-MOD','NEW':'GLCD250-MOD'}
epoch=dt.date(2000,1,1)
def day(s):return (dt.date.fromisoformat(s)-epoch).days
def date(d):return epoch+dt.timedelta(days=int(d))
def iso(d):return date(d).isoformat()
start=day('2017-01-01')
today=day(src['issue'])
def season(d):return (np.array(d)+1)%365.2425
def geo(i):
    lat,lon=meta[i][:2]
    a=int((lat+90)//5);b=int((lon+180)//5)
    return a*100+b,int(hashlib.sha256(f'{a}:{b}'.encode()).hexdigest()[:8],16)%5==0
def read(k,i):
    key=str(i)
    if k=='CCI':
        if key not in water.NameToInfo:return np.empty((0,10))
        return np.frombuffer(water.read(key),'<i4').reshape(10,-1).T/10.
    if k=='GLCD':
        return np.frombuffer(glcd.read(key),'<f4').reshape(3,-1).T.astype(float)
    with np.load(io.BytesIO(z.read('batch/'+key+'.npz')),allow_pickle=False) as f:
        d=f['days'].astype(float)
    r=d[d[:,0]<start,3]
    if not len(r):return np.empty((0,3))
    keep=d[:,3]>=max(3,math.ceil(np.percentile(r,95)/10))
    return d[keep,:3].round(5).astype('<f4').astype(float)
def meas(i,kind):
    f=kind+'/'+str(i)
    return json.loads(measurements.read(f)) if f in measurements.NameToInfo else []
def writecsv(file,rows):
    s=io.StringIO()
    w=csv.DictWriter(s,fieldnames=list(rows[0]),lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    write(file+'.csv',s.getvalue().encode('utf-8'))
def issues(k,h):
    end=day('2023-01-01') if k=='CCI' else day('2025-01-01')
    begin=day('2021-01-01') if k=='CCI' else day('2023-01-01')
    days=np.arange(start,end-h-6,7)
    return days[days>=begin]
def post(h):return np.arange(day('2023-01-01'),today-h-5,7)
def dec(k):return day('2021-12-28') if k=='CCI' else day('2023-12-28')
def freeze(d):return day(str(date(d).year-4)+'-12-31')
def phasegrid(k,t,h):
    days=np.arange(day('2025-01-01'))
    s=season(days)
    if k=='CCI':s=s.astype(int)
    phi=season(t+h+3)
    return np.abs((phi[None,:]-s[:,None]+182.62125)%365.2425-182.62125)<=28
# Reference, eligibility, forecasts and future labels remain distinct columns.
D=np.dtype([('id','i4'),('tile','i2'),('held','?'),('issue','i2'),('lead','i1'),('ref','?'),('support','i2'),
    ('ok','?'),('route','?'),('current','?'),('n','i1'),('event','i1'),('p80','f8'),('median','f8'),
    ('p_prior','f8'),('p_raw','f8')]+[(f'{v}_{a}',typ)for a in ('d60','fixed','d1458') for v,typ in [('p','f8'),('age','i2'),('support','i2')]])
def round5(p):return np.fromiter((round(float(v),5) for v in p),dtype=float,count=len(p))
def predict(a,t,G,cuts):
    out=np.zeros(len(t),dtype=D).view(np.recarray)
    out.issue=t
    out.event=-1
    for col in D.names:
        if D[col].kind=='f':out[col]=np.nan
    a=a[a[:,0]>=day('2002-01-01')]
    x=a[:,0].astype(int)
    j=x.searchsorted(start)
    if j<60 or x[j-1]-x[0]<730:return out
    med,p80=np.percentile(a[:j,1],[50,80])
    if p80<=med or p80<=0:return out
    out.ref=True
    out.p80=p80
    y=a[:,1]>p80
    n=G[x[:j]].sum(axis=0)
    u=G[x[:j][y[:j]]].sum(axis=0)
    out.support=n
    out.ok=n>=12
    out.p_prior=(u+2)/(n+10)
    frac=u/np.maximum(1,n)
    recent=G[x[j:]]
    for label,limit in cuts.items():
        assert np.all((limit>=start-1)&(limit<=t-60))
        last=x[np.searchsorted(x,limit,side='right')-1]
        assert np.all(last<=limit)
        out['age_'+label]=t-last
        use=recent & (x[j:,None]<=limit[None,:])
        count=use.sum(axis=0)
        hits=use[y[j:]].sum(axis=0)
        p=(hits+15*frac)/(count+15)
        out['support_'+label]=count
        if label=='d60':out.p_raw=p
        out['p_'+label]=round5(p)
    for col in D.names:
        if col.startswith('p_'):out[col][~out.ok]=np.nan
    return out
def labels(a,t,h):
    # Order statistics of observed days only, never fill a cloudy week.
    lo=a[:,0].searchsorted(t+h)
    hi=a[:,0].searchsorted(t+h+7)
    n=hi-lo
    assert (n<=7).all()
    v=np.full(len(t),np.nan)
    if n.any():
        ordered=np.sort(np.where(np.arange(7)<n[:,None],a[np.minimum(lo[:,None]+np.arange(7),len(a)-1),1],np.inf))
        v[n>0]=(ordered[np.arange(len(t)),(n-1)//2]+ordered[np.arange(len(t)),n//2])[n>0]/2
    return n,v
def asof(x):return np.array([day(r[0]) for r in x],dtype=int)
def nobs(x,t,h):return np.searchsorted(x,t+h+7)-np.searchsorted(x,t+h)
def panel(k,h,cci_masks):
    hist=issues(k,h)
    later=post(h)
    t=np.unique(np.r_[hist,dec(k),dec("GLCD"),later,today])
    ix=t.searchsorted(np.r_[hist,dec(k)])
    after=t.searchsorted(later)
    cuts=dict(d60=t-60,fixed=np.array([freeze(d)for d in t]),d1458=t-1458)
    G=phasegrid(k,t,h)
    hist_rows=np.empty((len(I[k]),len(ix)),dtype=D).view(np.recarray)
    post_rows=np.zeros((len(I[k]),len(later),5),dtype=np.int8)
    active=[]
    for j,i in enumerate(I[k]):
        a=read(k,i)
        assert np.all(np.diff(a[:,0])>0) and np.isfinite(a).all() and np.all(a[:,0].astype(int)==a[:,0])
        assert not len(a) or a[-1,0]<day('2023-01-01' if k=='CCI' else '2025-01-01')
        if k=='GLCD':
            matches=meas(i,'glcd')
            observed=a[a[:,0]>=day('2023-01-01')]
            assert np.array_equal(asof(matches),observed[:,0])
            assert np.array_equal(np.array([v[3:5] for v in matches],dtype=np.float32).reshape(-1,2),observed[:,1:])
        p=predict(a,t,G,cuts)
        p.id=i;p.lead=h;p.tile,p.held=geo(i)
        p.route=p.ok
        if k=='CCI':
            cci_masks[i]=dict(zip(t,p.ok))
        elif k=='GLCD' and i in cci_masks:
            p.route &= ~np.array([cci_masks[i][d] for d in t])
        if k!='NEW':
            row=catalog[i]
            flag=row['product'+str(h)]==names[k]
            assert flag==p.route[-1],(i,h,flag,k,p.route[-1])
            p.current=flag
            if flag:
                assert row['mode'+str(h)]=='season'
                assert float(row['p'+str(h)])==p.p_d60[-1],(i,k,h,p.p_d60[-1],row['p'+str(h)])
                assert float(row['baseline_p80_mg_m3' if h==14 else 'reference_p80_day30'])==round(float(p.p80[-1]),5)
                assert row['week'+str(h)+'_start']==iso(today+h) and row['week'+str(h)+'_end']==iso(today+h+6)
                active.append(dict(hydrolakes=i,lead=h,product=names[k],tile=geo(i)[0],held=int(geo(i)[1]),issue=iso(today),
                                    age_days=int(p.age_d60[-1]),last=iso(today-p.age_d60[-1]),reference_support=int(p.support[-1]),
                                    recent_season_support=int(p.support_d60[-1]),probability=p.p_d60[-1]))
        # Read future values only after all forecasts and routing are computed.
        q=p[ix]
        n,v=labels(a,q.issue,h)
        q.n=n;q.median=v
        known=(n>0)&q.ok
        q.event[known]=(v[known]>q.p80[known]).astype(int)
        hist_rows[j]=q
        post_rows[j,:,0]=p.ok[after]
        post_rows[j,:,1]=p.route[after]
        post_rows[j,:,2]=nobs(a[:,0],later,h)
        if k!='NEW':
            post_rows[j,:,3]=nobs(asof(meas(i,'glcd')),later,h)
            post_rows[j,:,4]=nobs(asof(meas(i,'olci')),later,h)
            if k=='GLCD':assert np.array_equal(post_rows[j,:,2],post_rows[j,:,3])
    return hist_rows,post_rows,active
def run():
    arrays={};active=[]
    for h in (14,30):
        masks={}
        for k in I:
            a,p,r=panel(k,h,masks)
            active.extend(r)
            arrays[k+str(h)]=a
            arrays['post'+k+str(h)]=p
            print(k,h,len(r),len(a),a.shape[1]-1,int(a[:,:-1].ok.sum()),int((a[:,:-1].ok&(a[:,:-1].n>=2)).sum()),flush=True)
        i={r['hydrolakes'] for r in active if r['lead']==h}
        assert i=={j for j,row in catalog.items() if row['status'+str(h)]=='ok'}
    writecsv('current',active)
    b=io.BytesIO()
    np.savez_compressed(b,**arrays)
    write('calendar.npz',b.getvalue())
    print('bytes',len(b.getvalue()))
if __name__=='__main__':run()
