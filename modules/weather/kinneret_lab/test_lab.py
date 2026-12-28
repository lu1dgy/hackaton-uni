import csv
import json
from datetime import timedelta
from pathlib import Path
import unittest

import numpy as np

import experiment as lab
import integrate


class KinneretTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows,cls.groups,_=lab.load()
        cls.report=json.loads((lab.HERE/'metrics.json').read_text())
        with (lab.HERE/'predictions.csv').open() as f:
            cls.output=list(csv.DictReader(f))

    def test_boundaries(self):
        for name,fit,n in [('validation',440,109),('historical_test',549,108)]:
            train,test=lab.partition(self.rows,name)
            self.assertEqual((len(train),len(test)),(fit,n))
            self.assertLessEqual(max(t[1] for t in train)+timedelta(days=8),min(t[0] for t in test))
            self.assertTrue(all(r[1]-r[0]==timedelta(days=7) for r in test))

    def test_predictions_and_missing_labels(self):
        for name in ('validation','historical_test'):
            _,test=lab.partition(self.rows,name)
            result=[r for r in self.output if r['split']==name]
            self.assertEqual([(str(r[0]),str(r[1]),r[3]) for r in test],
                             [(r['cutoff'],r['target_date'],float(r['observed'])) for r in result])
            for k,v in self.report[name]['scores'].items():
                y=np.array([float(r['observed']) for r in result])
                pred=np.array([float(r[k]) for r in result])
                self.assertTrue(np.all((pred>=0)&(pred<=1)))
                for metric,value in lab.metrics(y,pred).items():
                    self.assertAlmostEqual(value,v[metric],places=8)

    def test_target_mutation(self):
        train,test=lab.partition(self.rows,'historical_test')
        held=test[:4]
        changed=[(*r[:3],1-r[3],r[4]) for r in held]
        before=lab.estimate(train[::8],held,self.groups)
        after=lab.estimate(train[::8],changed,self.groups)
        for key in before:
            np.testing.assert_allclose(before[key],after[key],atol=1e-12)

    def test_choice_only_on_validation(self):
        best=min(lab.GROUPS,key=lambda k:self.report['validation']['scores'][k]['mae'])
        self.assertEqual(best,self.report['validation_choice'])
        self.assertIsNone(self.report['live_prediction'])
        self.assertEqual(len(integrate.data()['rows']),108)

    def test_guard_incompatible_release(self):
        with self.assertRaises(ValueError):
            integrate.patch('unexpected app revision')
