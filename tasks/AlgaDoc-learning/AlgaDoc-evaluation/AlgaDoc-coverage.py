"""Coverage on a fixed roster. Count cross-product coincidences only, no proxy scores."""
import runpy
from pathlib import Path
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-score.py'))).items() if not k.startswith('__')})
def coverage(h,k,V):
    t=post(h)
    assert max(t+h+6)<=today
    c=(k=='CCI')
    release=day(src['releases']['10.5281/zenodo.20347115' if c else '10.5281/zenodo.22912781'])
    last=day('2022-12-31' if c else '2024-12-31')
    allowed=t>release
    complete=t+h+6<=last
    assert not np.any(allowed&complete)
    subsets={'primary':V[:,:,1]>0,'live_ids':(V[:,:,1]>0)&np.array([catalog[i]['product'+str(h)]==names[k] for i in I[k]])[:,None]}
    if not c:subsets['any_glcd']=V[:,:,0]>0
    out=[]
    for yr in ['2023','2024','2025','2026','2023-26']:
        year=np.array([str(date(d).year)==yr or yr=='2023-26'for d in t])
        for s,season_mask in cut_dates(t,h).items():
            sel=year&season_mask
            if not sel.any():continue
            for cohort,mask in subsets.items():
                f=mask&sel
                obs=V[:,:,2]
                weekly=f&complete
                strict=weekly&(obs>=2)
                overall=len(catalog)*int(sel.sum())
                issued=(len(I[k]) if cohort!='live_ids' else sum(catalog[i]['product'+str(h)]==names[k] for i in I[k]))*int(sel.sum())
                conditional=f&allowed
                # Earlier archive needed for GLCD fallback is also released at this point.
                p=dict(panel=k,lead=h,cohort=cohort,issue_year=yr,season=s,first=iso(t[sel][0]),last=iso(t[sel][-1]),
                       ndates=int(sel.sum()),catalogue_weeks=overall,panel_weeks=issued,predictions=int(f.sum()),
                       availability=div(f.sum(),issued),catalogue_share=div(f.sum(),overall),ids=int(f.any(axis=1).sum()),
                       complete_archive=int(weekly.sum()),past_archive=int((f&~complete).sum()),
                       no_date=int((weekly&(obs==0)).sum()),single_date=int((weekly&(obs==1)).sum()),two_plus=int(strict.sum()),
                       two_plus_ids=int(strict.any(axis=1).sum()),two_plus_blocks=len(set(geo(i)[0] for i in np.array(I[k])[strict.any(axis=1)])),
                       two_plus_fraction=div(strict.sum(),f.sum()),glcd_any=int((f&(V[:,:,3]>0)).sum()),
                       glcd_two_complete=int((f&(V[:,:,3]>=2)&(t+h+6<=day('2024-12-31'))).sum()),
                       olci_any=int((f&(V[:,:,4]>0)).sum()),olci_two=int((f&(V[:,:,4]>=2)).sum()),
                       post_publication=int(conditional.sum()),post_pub_verified=int((strict&allowed).sum()))
                assert p['past_archive']+p['no_date']+p['single_date']+p['two_plus']==p['predictions']
                out.append(p)
    return out
def extras(h,k,primary):
    # Supplement: match the age of the actual GLCD archive, fixed D-727 = 28 Dec 2026 minus 31 Dec 2024.
    assert k!='CCI' and today-day('2024-12-31')==727
    t=np.r_[issues(k,h),dec(k)]
    a=primary.copy().view(np.recarray)
    G=phasegrid(k,t,h)
    for j,i in enumerate(I[k]):
        v=predict(read(k,i),t,G,{'fixed':t-727,'d60':t-60})
        assert np.array_equal(v.ok,a[j].ok)
        assert np.array_equal(v.p_d60,a[j].p_d60,equal_nan=True)
        a[j].p_fixed=v.p_fixed
        a[j].support_fixed=v.support_fixed
        a[j].age_fixed=v.age_fixed
    # Reuse the same metrics without substituting this exploratory arm in primary outputs.
    out=[]
    for group,rows in [('all',a),('geo',a[a[:,0].held])]+([('fallback',a),('live_ids',a[a[:,0].current])] if k=='GLCD' else []):
        times=cut_dates(t[:-1],h)
        for period,var in [(per,rows[:,:-1][:,idx].ravel().view(np.recarray))for per,idx in times.items()]+[('dec28',rows[:,-1])]:
            for r in summary(var,k,h,group,period,group=='fallback',True,fixed_min=727):
                if r['history']=='fixed':
                    r['history']='d727'
                    out.append(r)
    return out
def run():
    counts=[];supplement=[]
    with np.load(here/'AlgaDoc-calendar.npz',allow_pickle=False) as f:
        for h in (14,30):
            for k in ['CCI','GLCD']:
                counts+=coverage(h,k,f['post'+k+str(h)])
            for k in ('GLCD','NEW'):supplement+=extras(h,k,f[k+str(h)].view(np.recarray))
    writecsv('post-2022',counts)
    writecsv('GLCD-age727',supplement)
if __name__=='__main__':run()
