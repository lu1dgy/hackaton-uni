"""Check Kinneret on warm RONI issues using the independent GLCD product, not OLCI."""
import json
from pathlib import Path
import sys
from statistics import median

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from modules.outlook import enso, secondary
from modules.outlook.archive import day, iso
from modules.outlook.features import HORIZONS
from modules.outlook.forecast import read
from modules.outlook.train_enso import calendar

LAKE = 1414


def run(lead):
    meta = read('lakes')[str(LAKE)]
    fit = enso.models()[enso.model_key(enso.GLCD, lead)][str(LAKE)]
    archive = np.frombuffer(secondary.source().read(str(LAKE)), '<f4').reshape(3,-1).T
    dates = {int(t):float(chl) for t,chl,_ in archive}
    rows = []
    attempted = 0
    for t in calendar(enso.GLCD, lead)[0].tolist():
        issue = iso(t-lead)
        if issue < '2021-01-01':
            continue
        x = enso.signal(issue, replay=True)
        if x['value'] < .5:
            continue
        attempted += 1
        w = dict(lead=lead, status='no_history', start=iso(t))
        secondary.look(LAKE, t-lead, [w], meta)
        if w['status']!='ok':
            continue
        assert w['mode']=='season' and w['product']==enso.GLCD
        scenario = enso.comparison(w, x['value'], fit, None)
        if scenario['candidate'] is None:
            continue
        obs = [dates[d] for d in range(t,t+7) if d in dates]
        if len(obs) < 2:
            continue
        rows.append(dict(issue=issue, start=iso(t), roni_month=x['month'], roni=x['value'],
                         baseline=scenario['baseline'], candidate=scenario['candidate'],
                         exceeded=int(median(obs)>w['p80']), days=len(obs)))
    def error(key):
        return round(sum((r[key]-r['exceeded'])**2 for r in rows)/len(rows),8) if rows else None
    return dict(lead=lead, warm_issues=attempted, observed_weeks=len(rows),
                events=sum(r['exceeded'] for r in rows), p80=fit['p80'],
                baseline_brier=error('baseline'), brier=error('candidate'), rows=rows)


if __name__ == '__main__':
    out = dict(lake_id=LAKE, name='Kinneret / Tiberias', product=enso.GLCD, lag_months=enso.LAG,
               selection='All 2021–24 test issues with RONI >= 0.5 °C. Require two days of observed chlorophyll.',
               interpretation='Descriptive subset of the seasonal test. No OLCI or causal inference.',
               runs=[run(h) for h in HORIZONS])
    for r in out['runs']:
        print({k:v for k,v in r.items() if k!='rows'},r['rows'][0],r['rows'][-1])
    Path(__file__).with_suffix('.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
