"""AlgaDoc local level gates, archive consistency and end-to-end forecasts."""
import csv
import datetime
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from modules.outlook import level_effect as stage, level_series as series, forecast
from modules.outlook.archive import DATA, day, iso
from modules.outlook.forecast import read

DATE='2026-12-28'
ISSUE=day(DATE)


class LevelTest(unittest.TestCase):
    def test_real_coverage(self):
        archive=read('level-test')
        self.assertEqual(len(series.keys()),archive['series'])
        self.assertEqual(len(stage.models()),archive['lakes_with_fits'])
        for key in series.keys():
            values=series.series(key)
            meta=series.info(key)
            self.assertEqual(len(values),meta['n'])
            self.assertTrue(series.provisional_days(key)<=set(values))
            self.assertLess(max(values),ISSUE)
            self.assertEqual(values[max(values)],meta['last_m'])
            self.assertTrue(np.isfinite(list(values.values())).all())
            if key in stage.models():
                for field in ['track','datum']:
                    self.assertEqual(meta[field],stage.models()[key][field])
        for name,digest in archive['sources'].items():
            path=(DATA.parent/'reference' if 'OLCI-level' in name else DATA)/name
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),digest)

    def test_no_future_or_interpolation(self):
        gauge={ISSUE-i:100+i for i in range(50)}
        a=stage.sample(gauge,1,ISSUE)
        self.assertEqual((a['level_m'],a['change_m'],a['counts']),(110,-28,[7,7]))
        for i in [0,1,6,14,34,42]:
            gauge[ISSUE-i]=5000
        self.assertEqual(stage.sample(gauge,1,ISSUE),a)
        self.assertNotIn('change_m',stage.sample({ISSUE-7:4},10,ISSUE))
        pair=stage.sample({ISSUE-8:5,ISSUE-36:3},27,ISSUE)
        self.assertEqual(pair['change_m'],2)
        self.assertTrue(pair['complete'])

    def test_held_out_kinneret(self):
        check=read('level-test')['kinneret'][stage.CCI]
        for h,result in check.items():
            rows=[r for r in result['rows'] if r['in_range'] and 'olci' in r]
            self.assertTrue(all(r['days']>=2 and day(r['issued'])-day(r['through'])>=7
                                and '2021-01-01'<=r['issued'] and day(r['target'])+6<day('2023-01-01')
                                and 3<=day(r['issued'])-day(r['scene'])<=30 for r in rows))
            self.assertEqual(len(rows),len(set(r['issued'] for r in rows)))
            spec=result['model']['validation']['olci']
            self.assertEqual(spec['weeks'],len(rows))
            for k,metric in [('olci','baseline_brier'),('olci_level','brier')]:
                self.assertAlmostEqual(np.mean([(r[k]-r['event'])**2 for r in rows]),spec[metric],7)

    def test_applied_only_after_exact_mode_validation(self):
        spec=stage.models()['1414'][stage.CCI]['14']
        r=stage.sample(series.series('1414'),1,ISSUE)
        w=dict(status='ok',mode='olci',probability=.3,lead=14)
        a=stage.apply(w,r,spec,False)
        self.assertIsNotNone(a['candidate'])
        self.assertEqual(w['probability'],.3)
        self.assertFalse(a['applied'])
        self.assertEqual(stage.apply(w,dict(r,level_m=300),spec,False)['status'],'out_of_range')
        self.assertIsNone(stage.apply(w,stage.sample({},1,ISSUE),spec,False)['candidate'])
        self.assertFalse(stage.apply(w,dict(r,complete=True),dict(spec,validation={}),False)['applied'])

    def test_current_kinneret_and_replay(self):
        with patch.object(forecast,'utc',return_value=datetime.date.fromisoformat(DATE)):
            item=forecast.evaluate(1414,DATE)
            self.assertNotIn('level_forecast',forecast.evaluate(1414,'2022-05-16'))
        self.assertEqual(item['latest_water']['date'],'2022-12-30')
        self.assertEqual(item['level_forecast']['track'],series.info(1414)['track'])
        for w,r in zip(item['windows'],item['level_forecast']['windows']):
            self.assertEqual(r['counts'],[4,7])
            self.assertEqual(r['status'],'experimental')
            self.assertEqual(w['input_date'],'2026-12-24')
            self.assertEqual(w['probability'],r['baseline'])
            self.assertEqual(w['enso']['baseline'],w['probability'])
            self.assertIsNotNone(r['candidate'])
            self.assertNotEqual(r['baseline'],r['candidate'])

    def test_export_and_runtime(self):
        with (DATA/'AlgaDoc-outlook.csv').open(encoding='utf-8-sig') as f:
            exported={r['hydrolakes']:r for r in csv.DictReader(f)}
        self.assertEqual(set(series.keys()),{i for i,r in exported.items() if r['stage_source']})
        applied=set()
        candidates=set()
        with patch.object(forecast,'utc',return_value=datetime.date.fromisoformat(DATE)):
            for key in series.keys():
                e=forecast.evaluate(int(key),DATE)
                for w,t in zip(e['windows'],e['level_forecast']['windows']):
                    h=str(t['lead'])
                    self.assertEqual(t['status'],exported[key]['stage_status'+h])
                    self.assertEqual(str(int(t['applied'])),exported[key]['stage_applied'+h])
                    if t['candidate'] is not None:
                        candidates.add(key)
                    if t['applied']:
                        self.assertTrue(t['validation']['passed'] and t['complete'])
                        self.assertEqual(w['probability'],t['candidate'])
                        self.assertEqual(w['level_provisional'],t['provisional'])
                        self.assertEqual(w['enso']['baseline'],w['probability'])
                        self.assertNotEqual(t['candidate'],t['baseline'])
                        applied.add(key)
                    else:
                        self.assertEqual(t['baseline'],w['enso']['baseline'])
        stats=read('support')['counts']
        self.assertEqual(len(applied),stats['level_applied_any'])
        self.assertEqual(len(candidates),stats['level_candidate_any'])
        self.assertTrue(applied)


if __name__=='__main__':
    unittest.main()
