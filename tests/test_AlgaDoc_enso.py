"""Regression checks for the climate overlay and pre-issue data boundary."""
from datetime import date
import gzip
import hashlib
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modules.outlook import enso, forecast, train_enso, features, modelfeatures, secondary
from modules.outlook.archive import DATA, day, load


class AlgaDocENSO(unittest.TestCase):
    def test_index_cutoff_and_replay(self):
        self.assertEqual(enso.centre('2027-01-01'), '2026-08')
        self.assertEqual(enso.centre('2024-02-29'), '2023-09')
        r = forecast.evaluate(1414, '2022-01-01')
        self.assertEqual(r['enso']['month'], '2021-08')
        self.assertIsNone(r['enso']['latest'])
        for w in r['windows']:
            self.assertEqual(w['enso']['status'], 'replay')
            for field in ('weather','support','validation','candidate'):
                self.assertIsNone(w['enso'][field])

    def test_no_cross_lake_estimate_or_missing_index_substitution(self):
        w = dict(status='ok', probability=.25, p80=10, start='2027-01-11', mode='season',
                 rolling_baseline=.25)
        fit = dict(support=dict(min=-1.,max=1.), slopes=[.2]*4, screen=None, validation=None,
                   enabled=False,p80=10)
        for current, item, status in [(None,fit,'no_index'), (1.4,fit,'outside_range'),
                                      (1.,None,'no_history'), (1.,dict(fit,p80=11),'no_history')]:
            result=enso.comparison(w,current,item,None)
            self.assertEqual(result['status'],status)
            self.assertFalse(result['applied'])
            self.assertIsNone(result['candidate'])
        self.assertEqual(enso.comparison({},1.4,fit,None)['status'],'no_forecast')
        scenarios=enso.comparison(w,.8,fit,None)['scenarios']
        self.assertIsNone(scenarios['warm'])
        self.assertEqual(scenarios['neutral'],.25)
        self.assertLess(scenarios['cold'],.25)
        self.assertTrue(enso.comparison(w,.8,dict(fit,enabled=True),None)['applied'])
        self.assertFalse(enso.comparison(dict(w,mode='olci'),.8,dict(fit,enabled=True),None)['applied'])
        self.assertFalse(enso.comparison(w,.8,fit,None)['applied'])

    def test_product_specific_baseline_reproduction(self):
        # Match the original operational implementations independently, including the 60-day cutoff.
        for product in (enso.CCI,enso.GLCD):
            if product==enso.CCI:
                a=load(forecast.archive(),1414)
                build=features.build
                field=features.NAMES.index('recent_season_rate')
            else:
                a=np.frombuffer(secondary.source().read('1414'),'<f4').reshape(3,-1).T.astype(float)
                a=a[a[:,0]>=day('2002-01-01')]
                build=modelfeatures.build
                field=modelfeatures.NAMES.index('recent_season_p')
            for lead in (14,30):
                t=np.arange(day('2017-01-03'),day('2022-11-01'),53)
                x,ok,p80,_=build(a,[32.8078,35.5901],t,lead)
                candidate,eligible=train_enso.seasonal(a,p80,t+lead,lead,product)
                np.testing.assert_array_equal(ok,eligible)
                np.testing.assert_array_equal(candidate,np.round(x[:,field],5))
                fit=enso.models()[enso.model_key(product,lead)]['1414']
                trained,_=train_enso.train(a[a[:,0]<features.START],product,lead)
                self.assertEqual(trained['slopes'],fit['slopes'])
                self.assertEqual(trained['support'],fit['support'])

    def test_global_selection_prevents_unvalidated_updates(self):
        report=forecast.read('enso-test')
        raw=gzip.decompress((DATA/'AlgaDoc-enso-models.json.gz').read_bytes())
        self.assertEqual(report['models_sha256'],hashlib.sha256(raw).hexdigest())
        for key,group in report['groups'].items():
            fits=enso.models()[key]
            self.assertEqual(group['fitted'],len(fits))
            for fit in fits.values():
                if fit['enabled']:
                    self.assertTrue(group['passed'] and fit['selected'])
                    self.assertLess(group['test']['brier'],group['test']['baseline_brier'])
                    self.assertLess(fit['validation']['brier'],fit['validation']['baseline_brier'])

    def test_kinneret_fresh_and_saved_forecasts(self):
        # Dated Sentinel-3 scene from the AlgaDoc public response for HydroLAKES 1414.
        scene=['2026-12-24',52,160,2.47053,1.09606,2.26153,3.51328,1.4739,3.16469,
               'S3B_OL_2_WFR_20261224T080758_20261224T081058_0179_128_192_2340']
        issued='2026-12-28'
        with patch.object(forecast,'utc',return_value=date.fromisoformat(issued)):
            live=forecast.evaluate(1414,issued,update=dict(observations=dict(olci=[scene])))
            archived=forecast.evaluate(1414,issued)
            # The refreshed package already contains the 24 December scene.
            # Replay the previous package independently to check both input dates.
            original=forecast.read
            def previous(name):
                data=original(name)
                if name!='observation-index':
                    return data
                lake=data['1414']
                olci=lake['olci']
                # The old 22 December pass failed the 25% screen. A different
                # pass from that same day now has 134 valid cells, versus 25.
                tail=[r for r in olci['tail'] if r[0]<='2026-12-21']
                tail.append(['2026-12-22',25,160,5.74729,.4048,5.7004,8.83886,1.16438,8.61335,
                             'S3B_OL_2_WFR_20261222T071920_20261222T072220_0179_128_163_2340'])
                return {**data,'1414':{**lake,'olci':dict(olci,tail=tail,latest=tail[-1])}}
            with patch.object(forecast,'read',side_effect=previous):
                earlier=forecast.evaluate(1414,issued)
        self.assertEqual(live['enso']['value'],1.4)
        self.assertEqual([w['probability'] for w in archived['windows']],
                         [w['probability'] for w in live['windows']])
        for response,expected in [(live,[(.29006,.51149),(.44698,.67656)]),
                                  (earlier,[(.31904,.54559),(.45592,.68441)])]:
            for w,(baseline,candidate) in zip(response['windows'],expected):
                self.assertEqual(w['probability'], baseline)
                self.assertEqual(w['enso']['baseline'],baseline)
                self.assertEqual(w['enso']['scenarios']['neutral'],baseline)
                self.assertEqual(w['enso']['candidate'],candidate)
                self.assertEqual(w['enso']['status'],'experimental')
                self.assertFalse(w['enso']['applied'])


if __name__=='__main__':
    unittest.main()
