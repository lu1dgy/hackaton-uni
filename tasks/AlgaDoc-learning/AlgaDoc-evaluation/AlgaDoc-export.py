"""Provide compact, scoped summary data and exact-date audit. No combined score."""
import runpy
from pathlib import Path
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-calendar.py'))).items() if not k.startswith('__')})
def csvload(name):
    with (here/('AlgaDoc-'+name+'.csv')).open() as f:return list(csv.DictReader(f))
def anniversaries():
    rows=[]
    t=np.array([day(f'{y}-12-28')for y in range(2023,2027)])
    for h in (14,30):
        used=np.zeros((max(I['GLCD'])+1,len(t)),bool)
        for k in ('CCI','GLCD'):
            cap=day('2022-12-31'if k=='CCI'else'2024-12-31')
            release=day(src['releases']['10.5281/zenodo.20347115' if k=='CCI' else '10.5281/zenodo.22912781'])
            G=phasegrid(k,t,h)
            r=np.zeros((len(I[k]),len(t)),bool)
            counts=np.zeros((3,len(I[k]),len(t)),int)
            for j,i in enumerate(I[k]):
                s=read(k,i)
                # Only pre-2017 history decides whether this product is eligible.
                ok=predict(s[s[:,0]<start],t,G,{ }).ok
                if k=='CCI':
                    if i<len(used):used[i]=ok
                else:ok&=~used[i]
                r[j]=ok
                counts[0,j]=nobs(s[:,0],t,h)
                counts[1,j]=nobs(asof(meas(i,'glcd')),t,h)
                counts[2,j]=nobs(asof(meas(i,'olci')),t,h)
            for ix,d in enumerate(t):
                eligible=r[:,ix]
                n,g,o=counts[:,:,ix]
                closed=bool(d+h+6<=today)
                full=bool(d+h+6<=cap)
                matches=eligible&(n>=2)&full
                assert not (d>release and matches.any())
                if d==today:assert set(np.array(I[k])[eligible])=={i for i,l in catalog.items() if l['product'+str(h)]==names[k]}
                rows.append(dict(panel=k,lead=h,issue=iso(d),start=iso(d+h),end=iso(d+h+6),catalogue=len(catalog),
                    forecasts=int(eligible.sum()),closed=int(closed),within_archive=int(full),released_before_issue=int(d>release),
                    one_observation=int((eligible&(n==1)).sum()) if full else None,
                    verified_two=int(matches.sum()) if closed else None,
                    verified_blocks=len(set(geo(i)[0]for i in np.array(I[k])[matches])) if closed else None,
                    glcd_two_same_id=int((eligible&(g>=2)).sum()) if closed else None,
                    olci_two_same_id=int((eligible&(o>=2)).sum()) if closed else None))
    return rows
def typed(r):
    def convert(v):
        if v=='':return None
        try:return int(v)
        except ValueError:
            try:return float(v)
            except ValueError:return v
    return {k:convert(v) if k not in ('period','issue_year')else v for k,v in r.items()}
def run():
    exact=anniversaries()
    writecsv('anniversary',exact)
    daily=csvload('current')
    release=[]
    for k in ('CCI','GLCD'):
        for h in (14,30):
            y=[int(r['age_days']) for r in daily if r['product']==names[k] and int(r['lead'])==h]
            release.append(dict(panel=k,lead=h,catalogue=len(catalog),available=len(y),median_age_days=float(np.median(y)),
                      oldest_age_days=max(y),older_than_1461=sum(n>1461 for n in y),status='pending'))
    data=[typed(r) for f in ('kpi','GLCD-age727')for r in csvload(f)]
    chosen=[]
    for r in data:
        if r['min_days']!=2 or r['period'] not in ('all','issue_decjan','dec28'):continue
        k=r['panel'];co=r['cohort']
        if co not in ('all','geo','fallback'):continue
        if r['history'] not in ('fixed','d60',('d1458' if k=='CCI' else 'd727')):continue
        if r['period']!='all' and co!=('fallback' if k=='GLCD'else 'all'):continue
        if r['period']=='dec28' and co!='geo' and k!='NEW':
            if k=='GLCD':
                w=next(w for w in exact if w['panel']==k and w['lead']==r['lead'] and w['issue']=='2023-12-28')
                assert w['forecasts']==r['available'] and w['verified_two']==r['verified'] and w['verified_blocks']==r['blocks']
        chosen.append(dict(product=names[k],years=('2021–2022'if k=='CCI'else'2023–2024') if r['period']!='dec28'else iso(dec(k)),**r))
    postrows=[typed(r) for r in csvload('post-2022') if r['issue_year']=='2023-26'and r['cohort']=='primary' and r['season'] in ('all','issue_decjan')]
    key=dict(captured_utc=src['captured_utc'],issued=src['issue'],algorithm='rolling seasonal frequency',fit=False,
             scope='retrospective_within_product_only',prospective_eligible=0,live_score=None,procedures='AlgaDoc-protocol.md',
             retrospective_years={'CCI':[2021,2022],'GLCD':[2023,2024],'NEW':[2023,2024]},published=src['releases'],
             panels={'CCI':'Lakes_cci, 5551 catalogue IDs','GLCD':'GLCD250-MOD, 586 archived IDs',
                     'NEW':'GLCD250-MOD, additional 100 IDs outside all 100 published GLCD tiles'},
             coverage=postrows,current=release,anniversary=exact,retrospective=chosen)
    write('summary.json',text(key))
    print('Anniversaries',len(exact),'score slices',len(chosen))
if __name__=='__main__':run()
