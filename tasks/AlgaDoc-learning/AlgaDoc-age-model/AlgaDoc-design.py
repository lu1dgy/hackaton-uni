"""AlgaDoc. Pre-evaluation feasibility, no labels after the reference period."""
from pathlib import Path
import runpy
globals().update({k:v for k,v in runpy.run_path(str(Path(__file__).with_name('AlgaDoc-data.py'))).items() if not k.startswith('__')})
def run():
    eligible=0
    years=np.zeros((15,2),int)
    for i in ids:
        if spatial(i)[1]:continue
        a=read(i,refend)
        if len(a)<60 or np.ptp(a[:,0])<730:continue
        p50,p80=np.percentile(a[:,1],[50,80])
        if p50>=p80 or p80<=0:continue
        eligible+=1
        counts=np.histogram(a[:,0],[day(f'{j}-01-01') for j in range(2002,2018)])[0]
        years[:,0]+=counts>0
        years[:,1]+=counts
    summary=dict(nonheld_reference_ids=eligible,period={str(k):dict(ids=int(row[0]),days=int(row[1]))for k,row in enumerate(years,2002)},
                 first_possible=iso(refend+GAP),first_sunday=iso(dates(14)[0]),eligible_asof_labeled_train=0)
    for h in [14,30]:
        result={}
        for label,first,end in [('train','2017-01-01','2020-01-01'),('development','2020-01-01','2021-01-01')]:
            calendar=np.arange(day('2017-01-01'),day(end)-h-6,7)
            d=calendar[calendar>=day(first)]
            enough=d[d-GAP>=refend]
            assert not len(enough)
            result[label]=dict(before_lag_dates=len(d),earliest_possible_outcome=iso(refend+GAP+h+6),after_lag_dates=len(enough),eligible_lakes=0)
        summary[str(h)]=result
    assert eligible==1739
    write('design',summary)
    print('Reference IDs outside reserved blocks',eligible,'Earliest admissible issue',summary['first_possible'],'Pre-2021 weekly training/development rows',0)
if __name__=='__main__':run()
