"""Display the independent, frozen paired-history audit without reinterpreting it as live skill."""
import csv,hashlib,json
from .archive import DATA
INPUT=DATA.parents[2]/'tasks/AlgaDoc-learning/AlgaDoc-evaluation'
HASHES={'AlgaDoc-kpi.csv':'547d514598a61cf93c387adbaeffc7c81dc9d984df4e264e768e5ce6c69a8d1f',
        'AlgaDoc-GLCD-age727.csv':'12626c62b577b73e85be2e244c1553370b110ab0537f3fd7bc5a0aa04bb1bb0a'}

def run():
    rows=[]
    for name,digest in HASHES.items():
        path=INPUT/name
        assert hashlib.sha256(path.read_bytes()).hexdigest()==digest
        with path.open()as f:
            rows.extend(r for r in csv.DictReader(f) if r['period']==r['cohort']=='all' and r['min_days']=='2')
    out={'sources':HASHES,'snapshot':'2026-12-28T01:22:57Z','prospective_score':None,
         'scope':'Paired archive replay. At least two target days per week. All eligible lakes in the source snapshot. These are historical discrimination and probability scores, not current performance.'}
    for panel,product,gap,period in [('CCI','Lakes_cci',1458,'2021–22'),('GLCD','GLCD250-MOD',727,'2023–24')]:
        out[product]={}
        for lead in ['14','30']:
            def pick(days):
                r,=[r for r in rows if r['lead']==lead and r['panel']==panel and r['history']=='d'+str(days)]
                assert 0<=float(r['auc'])<=1 and 0<=float(r['brier'])<=1
                return r
            a,b=pick(60),pick(gap)
            for k in ('verified','verified_ids','positives','blocks'):assert a[k]==b[k]
            assert abs(float(b['brier'])-float(a['brier'])-float(b['delta_brier_vs_d60']))<1e-6
            out[product][lead]=dict(period=period,product=product,minimum_days=2,weeks=int(a['verified']),
                lakes=int(a['verified_ids']),blocks=int(a['blocks']),history_gap_days=gap,
                auc_60=float(a['auc']),auc_gap=float(b['auc']),brier_60=float(a['brier']),brier_gap=float(b['brier']),
                difference_ci95=[float(b['delta_lo']),float(b['delta_hi'])])
    (DATA/'AlgaDoc-history-age.json').write_text(json.dumps(out,indent=1,ensure_ascii=False,allow_nan=False))
if __name__=='__main__':run()
