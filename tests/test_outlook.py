"""Offline validation of the production feature builders and exported AlgaDoc models."""
import datetime as dt,io,gzip,json,zipfile,unittest,sys,csv,tempfile
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'design/globe')]
from modules.outlook.archive import load,iso,day,DATA
from modules.outlook.forecast import evaluate,read,archive,ensemble
from modules.outlook.features import build,bounds,NAMES
from modules.outlook.live import merge
from modules.outlook.spatial import reduce_frames,utc
from modules.outlook import modelfeatures,updated
import outlook

class TestAlgaDoc(unittest.TestCase):
    def test_ensemble_wind_components(self):
        start=day('2026-10-01')
        time=[iso(start+j)for j in range(37)]
        daily={'time':time}
        for k in ['']+[f'_member{j:02d}'for j in range(1,12)]:
            daily['wind_speed_10m_mean'+k]=[3]*37
            daily['wind_direction_10m_dominant'+k]=[270]*37
        daily['wind_direction_10m_dominant_member11'][17]=None
        a=ensemble({'daily':daily},time[0],14)['weekly_wind_index']
        np.testing.assert_allclose(a['east_north_ms'],[[3,0]]*11,atol=.0001)
        b=ensemble({'daily':daily},time[0],30)['weekly_wind_index']
        self.assertEqual(b['n'],12)

    def test_season_over_year_boundary(self):
        g=dict(mask=np.ones((8,8),bool),weights=np.ones(64)/64,area=12)
        def frame(d,v):return d,np.full(64,v),np.zeros(64),1,[]
        now=[frame('2026-12-23',.3),frame('2026-12-19',.2)]
        old=[frame('2025-12-29',.05),frame('2026-01-04',.15)]
        self.assertNotIn('season',reduce_frames(g,now,[],old))
        data=reduce_frames(g,now,[],old+[frame('2024-12-27',0.)])
        self.assertAlmostEqual(data['season']['delta_median'],.25)
        self.assertNotIn('change_per_day',reduce_frames(g,[now[0],old[0]],[]))

    def test_optical_lineage(self):
        h=read('optical-history')
        keys=set()
        for i,rec in h.items():
            self.assertEqual(int(i),rec['hydrolakes'])
            for r in rec['days']:
                t=day(r['date'])
                self.assertNotIn((i,t),keys)
                keys.add((i,t))
                self.assertTrue(all(0<t-day(d)<=45 for d in r['recent_dates']))
                if r['recent_fraction'] is not None:
                    self.assertTrue(len(set(r['recent_dates']))>=2)
                    self.assertGreaterEqual(r['support']['recent'][1],.1)
        self.assertEqual(len(keys),read('optical-audit')['days'])

    def test_operational_weather(self):
        from modules.outlook.anomalies import contrasts
        y=np.random.default_rng(42).uniform(size=(2350,7))
        d=2300
        base=contrasts(y,0,[d])
        y[d-4:]+=42
        np.testing.assert_allclose(contrasts(y,0,[d]),base)
        y[d-5,:]=np.nan
        self.assertFalse(np.isfinite(contrasts(y,0,[d])).all())
        i=1414
        info=evaluate(i,str(utc()),update={'power':{'issued':'2019-01-01','summary':{'stale':True}}})
        self.assertNotIn('stale',info.get('power_history')or{})
        self.assertNotIn('power',info['water_since_2023']['refresh'])
        for w in info['windows']:
            if w.get('mode')=='season':self.assertEqual(w['probability'],w['rolling_baseline'])
            for k,x in w.get('water_forecasts',{}).items():
                lo,hi=x['interval80']
                self.assertTrue(lo<=x['value']<=hi)
                if x['source']=='NASA POWER':
                    status=read('water-weather')[k+str(w['lead'])]
                    self.assertTrue(status['enabled'])
                    self.assertLess(x['test']['mae'],x['test']['seasonal_mae'])

    def test_coverage_ledger(self):
        report=read('coverage')['metrics']
        self.assertEqual([v['metric'] for v in report],list(range(1,14)))
        with (DATA/'AlgaDoc-coverage.csv').open(encoding='utf-8-sig') as f:
            rows=list(csv.reader(f))[1:]
        for v in report:
            r=[a for a in rows if a[0]==str(v['metric'])]
            self.assertEqual(len({i for a in r for i in a[-1].split('|') if i}),v['lakes'])
            self.assertEqual(min(a[8]for a in r),v['start'])
            self.assertEqual(max(a[9]for a in r),v['end'])
            self.assertLessEqual(v['end'],str(utc()))

    def test_station_details(self):
        from modules.outlook.live import series
        aus=series(1426401,{})['series']['temperature']
        pair=[row for row in aus if row[0]=='2024-12-24' and row[1].endswith('LTG249') and row[2]==23.2 and row[4]=='']
        self.assertEqual({r[6] for r in pair},{'surface · digital probe','bottom · digital probe'})
        data=series(870,{})['series']['temperature']
        self.assertTrue(any(r[1]=='Weiss G' and r[0][:4]=='2024' and r[3]=='°C'for r in data))
        for i,src,station,local in read('GEMS-audit')['passed']:
            self.assertLess(local['fit_end'],local['test_start'])
            self.assertLess(local['adjusted_mae'],min(local['raw_mae'],local['median_mae']))

    def test_issue_is_causal(self):
        a=load(archive(),1414)
        meta=read('lakes')['1414']
        for h in (14,30):
            t=day('2021-08-01')
            altered=a.copy()
            altered[altered[:,0]>t-2,1:]=532
            expected=build(a,meta,[t],h)[0]
            np.testing.assert_allclose(expected,build(altered,meta,[t],h)[0],equal_nan=True)
            np.testing.assert_allclose(expected,build(a[a[:,0]<=t-2],meta,[t],h)[0],equal_nan=True)
            s=np.array([[t+h-1,0],[t+h,10],[t+h+6,16],[t+h+7,80]],float)
            y,n=bounds(s,np.array([t,t+50]),h)
            self.assertEqual(list(n),[2,0]);self.assertEqual(y[0],13)

    def test_glcd_latency(self):
        t=day('2021-08-01')
        a=load(archive(),1414)[:,[0,1,4]]
        b=a.copy();b[b[:,0]>t-3,1:]=999
        x=np.arange(700,dtype=float).reshape(100,7)
        z=x.copy();z[-4:,:]=999
        for h in (14,30):
            left=modelfeatures.build(a,[32,35],[t],h,(t-99,x))[0]
            right=modelfeatures.build(b,[32,35],[t],h,(t-99,z))[0]
            np.testing.assert_allclose(left,right,equal_nan=True)

    def test_stale_and_future_inputs(self):
        t=day('2026-10-30')
        for key,lag in updated.MIN_AGE.items():
            for age in (-1,0,lag-1,lag,30,31,180):
                row=[iso(t-age),35,100,20,1]
                self.assertEqual(updated.eligibility(key,t,row)=='ok',lag<=age<=30)
        self.assertEqual(updated.eligibility('olci',t,[iso(t-5),3,160,9,1]),'low_coverage')
        r=updated.current('aqua',t,{'tail':[[iso(t-11),30,40,22,1],[iso(t-3),30,40,20,1]]})
        self.assertEqual(r[0],iso(t-11))

    def test_update_merge(self):
        today=str(utc())
        v=[today,55,100,22,1]
        obj=merge({},{'observations':{'aqua':[v]}})
        r=merge(obj,{'observations':{'aqua':[[today,30,100,24,2]]}})
        self.assertEqual(r['aqua']['n'],1)
        self.assertEqual(r['aqua']['latest'],v)

    def test_replay_and_unknown(self):
        r=evaluate(1414,'2022-06-05')
        self.assertNotIn('water_since_2023',r)
        self.assertNotIn('power_history',r)
        for w in r['windows']:
            self.assertEqual(w['mode'],'recent')
            self.assertEqual(day(w['start'])-day(r['issued']),w['lead'])
            self.assertEqual(day(w['end'])-day(w['start']),6)
            self.assertTrue(0<w['probability']<1)
        u=evaluate(1427688,str(utc()))
        if '1427688' not in read('lakes') and '1427688' not in read('GLCD-archive'):
            self.assertTrue(all('probability' not in w for w in u['windows']))
    def test_spatial_pairing(self):
        g=dict(mask=np.ones((10,10),bool),weights=np.full(100,.01),area=125.)
        def frame(t,x):return (t,x,np.zeros(100),float(np.isfinite(x).mean()),[])
        a=np.r_[np.ones(25)*.1,np.zeros(50),np.full(25,np.nan)]
        b=np.zeros(100)
        r=reduce_frames(g,[frame('2026-12-21',a),frame('2026-12-16',b),frame('2026-12-09',b)],[],[frame('2025-11-28',b),frame('2025-12-20',b)])
        self.assertEqual(r['recent']['anomaly_km2'],31.25)
        self.assertAlmostEqual(r['recent']['fraction'],1/3,4)
        self.assertEqual(r['recent']['whole_lake_bounds'],[.25,.5])
        self.assertNotIn('season',r)
    def test_query_bounds(self):
        with tempfile.TemporaryDirectory() as root:
            for q in ['lake_id=0','lake_id=1&lake_id=2','lake_id=1414&date=2037-11-01','lat=nan&lon=35','lake_id=abc','lake_id=1414&source=abc','lake_id=1414&refresh=1&conditions=1']:
                self.assertEqual(outlook.lookup(q,Path(root))[0],400,q)
            code,response=outlook.lookup('lake_id=1414&series=1',Path(root))
            self.assertEqual(code,200)
            for name,values in response['series'].items():
                self.assertEqual([r[0] for r in values],sorted(r[0] for r in values))
                self.assertTrue(all('2023-01-01'<=r[0]<=str(utc()) for r in values))
    def test_campaign_provenance(self):
        from modules.outlook.rebuild import STEPS
        for key in ('monitoring','field_import','sample_sites'):
            self.assertLess(STEPS.index(key),STEPS.index('fresh'))
        self.assertLess(STEPS.index('field_import'),STEPS.index('ledger'))
        self.assertLess(STEPS.index('ledger'),STEPS.index('batch --live'))
        self.assertLess(STEPS.index('optical_series'),STEPS.index('sample_sites'))
        report=read('station-import')
        self.assertEqual(report['accepted'],report['core_samples']+report['additional_samples'])
        index=read('field-index')
        with zipfile.ZipFile(DATA/'AlgaDoc-field-samples.zip') as z:
            self.assertEqual(set(z.namelist()),set(index))
            seen=set()
            for key in z.namelist():
                self.assertTrue(index[key]['name'].strip())
                for r in json.loads(z.read(key)):
                    self.assertNotIn(r['id'],seen)
                    self.assertEqual(r['hylak_id'],key)
                    self.assertGreaterEqual(r['date'],'2023-01-01')
                    seen.add(r['id'])
            self.assertEqual(len(seen),report['accepted'])
        self.assertIn('Permission is hereby granted',index['1261']['license_notice'])
        self.assertEqual(read('monitoring')['tests']['rows'],sum(a['n'] for a in read('test-index').values()))
        self.assertGreater(read('test-index')['66']['censored'],0)
        self.assertNotIn('toxin_monitoring',evaluate(66,'2022-06-05'))

    def test_snapshot(self):
        with (DATA/'AlgaDoc-outlook.csv').open(encoding='utf-8-sig') as f:
            rows=list(csv.DictReader(f))
        c=read('support')['counts']
        self.assertEqual(len(rows),len({r['hydrolakes']for r in rows}))
        self.assertEqual(len(rows),c['fresh_any']+c['season_only']+c['unavailable'])
        self.assertEqual(c['both'],sum(1 for r in rows if r['p14'] and r['p30']))
        for r in rows:
            for h in ('14','30'):
                p=r['p'+h]
                self.assertEqual(bool(p),r['status'+h]=='ok')
                if p:self.assertTrue(0<=float(p)<=1)
                if r['input'+h]:
                    self.assertTrue(0<day(r['issue_UTC'])-day(r['input'+h])<=30)
    def test_dates_and_archive(self):
        with zipfile.ZipFile(DATA/'AlgaDoc-measurements.zip')as z:
            self.assertIsNone(z.testzip())
            for key in z.namelist():
                series=json.loads(z.read(key))
                self.assertEqual([r[0]for r in series],sorted(set(r[0]for r in series)))
                self.assertTrue(all(r[1]>=3 for r in series))
                if key.startswith('aqua/'):self.assertTrue(all(-2<=r[3]<=45 and r[1]>=r[2]*.25 for r in series))
                if key.startswith('olci/'):self.assertTrue(all(r[3]>0 and r[6]>0 for r in series))
if __name__=='__main__':unittest.main()
