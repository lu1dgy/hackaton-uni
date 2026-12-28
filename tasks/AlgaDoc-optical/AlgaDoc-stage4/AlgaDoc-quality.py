"""Offline regressions on real AlgaDoc records, including random-access COG bytes."""
import collections,datetime as dt,importlib,io,unittest,warnings
import numpy as np
regression=importlib.import_module('AlgaDoc-regression')
s,series,c,op=regression.s,regression.series,regression.c,regression.op

class Global(regression.Quality):
    # In stage3 the field snapshot is deliberately newer than the active network plan.
    def test_global_field(self):
        self.assertEqual(len(self.fields),len(self.raw))
        self.assertEqual(len(self.raw),self.a['station_audit']['rows'])
        self.assertEqual(op.digest(series.SAMPLES.read_bytes()),self.a['station_sha256'])
        self.assertEqual(self.h['as_of'],self.utc.date().isoformat())
        self.assertLessEqual(self.utc,s.now())
        for f in self.raw:
            self.assertNotEqual(f['station_kind'],'station_center_only')
            self.assertLessEqual(op.DAY(f['date']),self.utc.date())
            self.assertLessEqual(dt.datetime.fromisoformat(f['observed_by_utc']),self.utc)
            if f['available_utc']:self.assertLessEqual(dt.datetime.fromisoformat(f['available_utc']),self.utc)
            self.assertGreaterEqual(float(f['value']),0)
            self.assertTrue(np.isfinite(float(f['value'])))
            if f['dataset']!='WQP':self.assertIn(f['license'],s.ALLOWED|{'MIT'})

    def test_release_dates(self):
        for i,l in self.lakes.items():
            expected=[r for r in l['days'] if r['date']<str(self.utc.date()) and r['comparisons_created'] and
                      dt.datetime.fromisoformat(r['comparisons_created'])<=self.utc]
            self.assertEqual(op.observed_before(l,self.utc),expected)
            for r in l['days']:
                if not r['comparisons_created']:continue
                no_earlier=dt.datetime.fromisoformat(r['comparisons_created'])-dt.timedelta(microseconds=1)
                self.assertNotIn(r,op.observed_before(l,no_earlier))
                for anchor,ds in r['season_dates'].items():
                    self.assertTrue(all(abs((op.DAY(x)-op.DAY(anchor)).days)<=30 and x<r['date'] for x in ds))
                    self.assertIn(op.DAY(anchor),[op.anniversary(op.DAY(r['date']),y) for y in [1,2,3]])

    def test_joint_links(self):
        self.assertEqual(len(self.p),self.a['linked']['pairs'])
        for m in self.p:
            i,d=regression.published_lake(m)
            row=self.by[i,d]
            sample=self.fields[m['field_id']]
            self.assertEqual(m['station_kind'],sample['station_kind'])
            self.assertEqual(m['glcd_pm1'],str(sample['glcd_pm1']))
            self.assertEqual(m['olci_pm1'],str(sample['olci_pm1']))
            self.assertEqual(m['catalog_created'],row['catalog_created'] or '')
            self.assertEqual(m['comparisons_created'],row['comparisons_created'] or '')
            self.assertEqual(m['coverage'],str(row['coverage']))
            if m['sample_time_utc']:
                when=dt.datetime.fromisoformat(m['sample_time_utc'])
                yes=row['comparisons_created'] and row in op.observed_before(self.lakes[i],when)
                self.assertEqual(bool(yes),m['strict_pre_sample']=='1')
            if not m['catalog_created']:self.assertEqual(m['strict_pre_sample'],'0')

    def test_field_masks(self):
        for l in self.fresh.values():
            g,_=op.geometry(l['hydrolakes'],self.geometry[l['hydrolakes']])
            for r in l['days']:
                frame=regression.get_raw(r['source'])
                d,x,_,a,scenes=op.validate(g,frame['frame'],self.utc.date(),frame['grid_sha256'])
                self.assertGreaterEqual(a,.1)
                self.assertEqual(int(np.isfinite(x).sum()),r['cells'])
                self.assertEqual(r['date'],d)
                self.assertRaises(ValueError,op.validate,g,frame['frame'],op.DAY(d)-dt.timedelta(days=1),g['grid_id'])
                other=next(row for row in self.lakes.values() if row['grid_sha256']!=g['grid_id'])
                self.assertRaises(ValueError,op.validate,g,frame['frame'],self.utc.date(),other['grid_sha256'])

def run():
    names=['test_snapshot_and_gaps','test_original','test_cog','test_station_links','test_timing',
           'test_global_field','test_release_dates','test_joint_links','test_field_masks']
    buf=io.StringIO()
    with warnings.catch_warnings():
        warnings.simplefilter('ignore',PendingDeprecationWarning)
        out=unittest.TextTestRunner(stream=buf,verbosity=1).run(unittest.TestSuite(Global(k) for k in names))
    if not out.wasSuccessful():raise ValueError(buf.getvalue())
    frames=[r for l in Global.fresh.values()for r in l['days']]
    return dict(passed=out.testsRun,tests=names,field_campaign_replayed=len(frames),
                stac_scenes=len({m for r in frames for m in r['scenes']}))
