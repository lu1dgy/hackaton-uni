import csv
from datetime import date, timedelta
import json
from pathlib import Path
import tempfile
import unittest

import experiment
import warning as w


class WarningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.obs=w.station()
        cls.rows,cls.groups,_=experiment.load()
        cls.ref=json.loads((w.HERE/'warning.json').read_text())

    def test_receipt_date(self):
        self.assertEqual(len(self.obs),599)
        self.assertIsNone(w.optical(self.obs,date(2019,9,26)))
        self.assertIsNotNone(w.optical(self.obs,date(2019,9,26),True))
        self.assertIsNone(w.optical(self.obs,date(2026,12,27)))
        self.assertEqual(w.optical(self.obs,w.ISSUE)['delta'],.061585)
        self.assertIsNone(w.optical(self.obs,w.ISSUE+timedelta(days=22)))

    def test_future_scenes_do_not_change_past(self):
        d=date(2019,9,26)
        kept=[x for x in self.obs if x[0].date()<d-timedelta(days=2)]
        self.assertEqual(w.optical(kept,d,True),w.optical(self.obs,d,True))

    def test_holdout_cannot_choose_model_or_cutoff(self):
        changed=[(a,b,c,float(y<=.0491) if c=='historical_test' else y,x) for a,b,c,y,x in self.rows]
        r,_=w.evaluate(changed,self.groups,self.obs)
        self.assertEqual(r['selected'],self.ref['selected'])
        for k,v in r['models'].items():
            self.assertAlmostEqual(v['cut'],self.ref['models'][k]['cut'])
            self.assertEqual(v['validation'],self.ref['models'][k]['validation'])

    def test_missing_weeks_and_months(self):
        self.assertEqual(self.ref['calendar']['issues'],208)
        self.assertEqual(self.ref['calendar']['verified_samples'],108)
        self.assertEqual(self.ref['verified_historical_pairs'],0)
        self.assertIsNone(self.ref['snapshot']['biomass'])
        self.assertEqual([int(m) for m,row in self.ref['month_rule'].items() if row['flag']],[2,3])

    def test_rebuild(self):
        with tempfile.TemporaryDirectory() as root:
            r=w.run(Path(root))
            self.assertEqual((Path(root)/'warning.csv').read_bytes(),(w.HERE/'warning.csv').read_bytes())
            self.assertEqual(r['models']['month']['historical_test']['hits'],4)
            self.assertEqual(r['models']['month']['historical_test']['false_alerts'],17)
            self.assertEqual(r['overlap_with_assumed_48h_latency']['either']['hits'],4)
