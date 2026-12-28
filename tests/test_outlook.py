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
    def test_olci_comparison_is_past_only_and_season_balanced(self):
        # Synthetic means. Dates near the same anniversary are one season even across New Year.
        def row(d,v,n=8,total=10):return [d,n,total,v,0.25]
        when=day('2026-01-05')
        chosen=row('2025-12-31',9)
        record=dict(latest=row('2026-01-01',20,2),tail=[row('2025-12-29',5),chosen,row('2026-01-01',20,2)])
        history=[row('2024-12-12',1),row('2024-12-23',2),row('2025-01-03',3),row('2023-12-31',10),
                 row('2023-12-28',30,2),row('2024-11-30',80),row('2025-12-30',33,9,12),
                 row('2025-12-29',18,4),row('2026-01-07',50),row('2026-12-31',80)]
        c=updated.olci_comparison(when,record,lambda:history)
        self.assertEqual(c['latest_check'],'low_coverage')
        self.assertEqual(c['screened']['date'],chosen[0])
        self.assertEqual((c['previous']['mean'],c['elapsed_days'],c['change_per_day']),(5,2,2))
        self.assertEqual([v['median'] for v in c['reference']],[2,10])
        self.assertEqual((c['reference_median'],c['difference']),(6,3))
        self.assertFalse(c['comparison_enters_forecast'])
        self.assertNotIn('difference',updated.olci_comparison(when,record,lambda:history[:3]))
        self.assertIsNone(updated.olci_comparison(when+31,record,lambda:self.fail('read stale archive')))
        near=row('2026-01-04',7)
        self.assertEqual(updated.olci_comparison(when,dict(latest=near),lambda:self.fail('read early archive'))['latest_check'],'within_processing_delay')
        leap=updated.olci_comparison(day('2024-03-04'),dict(latest=row('2024-02-29',2)),
                                     lambda:[row('2023-02-28',1),row('2024-02-14',1)])
        self.assertEqual(leap['reference'][0]['center'],'2023-02-28')
        self.assertNotIn('change_per_day',leap)

    def test_olci_evidence_matches_applied_input(self):
        r=evaluate(1414,str(utc()))
        c=r.get('olci_comparison',{})
        for w in r['windows']:
            if w.get('mode')=='olci':
                self.assertEqual(c['screened']['date'],w['input_date'])
                self.assertEqual(c['screened']['mean'],w['input_mean'])
                self.assertEqual(c['screened']['valid'],w['input_n'])
        self.assertNotIn('olci_comparison',evaluate(1414,'2022-06-05'))

    def test_olci_transfer_replays_its_own_weights_at_operational_archive_age(self):
        lag=read('lag-test')
        self.assertEqual(lag['cci_gap'],1458)
        for h in ('14','30'):
            spec=read('transfer')[h]['olci']
            if not spec.get('weights'):
                self.assertFalse(spec['enabled'])
                continue
            replay=lag[h]['locked_transfer']
            self.assertEqual(spec['weights'],replay['weights'])
            self.assertEqual(spec['intercept'],replay['intercept'])
            self.assertEqual(spec['archive_gap_passed'],not replay['failures'])
            self.assertEqual(spec['enabled'],spec['short_gap_passed'] and replay['passed'])
            if spec['enabled']:
                for k in ('geographic','time','development','two_days'):
                    v=replay[k]
                    self.assertLess(v['brier'],min(v['control_brier'],v['season_brier']))
                self.assertGreater(min(replay['geographic'][k][0] for k in ('vs_control','vs_season')),0)

    def test_named_fallback_keeps_the_verified_station_coordinates(self):
        from unittest.mock import patch
        from modules.outlook import extend
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory)
            (base/'interior.json').write_text('{}')
            data={'field-index':{'140768':dict(name='',country='Finland',x=24.,y=61.)},
                  'lakes':{},'optical-sites':{}}
            with patch.object(extend,'CACHE',base), patch.object(extend,'read',side_effect=data.__getitem__), patch.object(extend,'save'):
                row=extend.export({'140768'})['140768']
                self.assertEqual(row['name'][0],'Lake 140768')
                self.assertEqual(row['meta'],[61.,24.,'Finland'])
                self.assertEqual(row['position_kind'],'station location')
                data['field-index']['140768']['y']=91.
                with self.assertRaises(ValueError):extend.export({'140768'})

    def test_read_during_refresh(self):
        from unittest.mock import patch
        from modules.outlook import live
        class Busy:
            def __enter__(self):raise AssertionError('Series view tried to wait for network')
            def __exit__(self,*args):pass
        with patch.object(live,'LOCKS',[Busy()]),patch.object(live,'cached',return_value={'checked_at':123}):
            self.assertEqual(live.refresh(1414,Path('.'))['checked_at'],123)

    def test_refresh_aqua_preserves_water_series(self):
        issued=str(utc())
        update={'power':{'issued':issued,'aqua':{str(h):{'air':{}} for h in (14,30)}}}
        for lake in (1414,78):
            with self.subTest(lake=lake):
                expected=evaluate(lake,issued)
                actual=evaluate(lake,issued,update=update)
                self.assertEqual(actual['windows'],expected['windows'])
                self.assertEqual(actual.get('history_days'),expected.get('history_days'))
                self.assertEqual(actual['aqua_outlook'],expected['aqua_outlook'])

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

    def test_measurement_bounds_and_modelled_exchange(self):
        from modules.outlook.live import series
        import hashlib
        audit=read('water-audit')
        ctx=read('water-context')
        raw=(DATA/'AlgaDoc-water-context.zip').read_bytes()
        self.assertEqual(audit['archive_sha256'],hashlib.sha256(raw).hexdigest())
        self.assertFalse(audit['model_input'])
        count=bounds=flows=0
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            for i,entry in ctx.items():
                q=entry.get('exchange')
                if q and q['status']!='estimated':self.assertIsNone(q['residence_days'])
                if i not in z.NameToInfo:
                    self.assertNotIn('chemistry',entry)
                    self.assertFalse(q['records'])
                    continue
                detail=json.loads(z.read(i))
                for row in detail['observations']:
                    v=dict(zip(detail['columns'],row,strict=True))
                    self.assertEqual(bool(v['value']),v['qualifier']=='eq')
                    self.assertEqual(bool(v['reported_bound']),v['qualifier']=='lt')
                    self.assertIn(v['source'],entry['chemistry']['sources'])
                    bounds+=v['qualifier']=='lt'
                    count+=1
                for f,source in zip(detail['flows'],q['records'] if q else [],strict=True):
                    self.assertEqual(f['series'][-1],source['latest'])
                    self.assertEqual(len(f['series']),source['n'])
                    if f['kind']=='irrigation_withdrawal':
                        self.assertEqual(f['scope'],'one_irrigation_canal')
                        self.assertEqual(f['unit'],'m3')
                    flows+=source['n']
        self.assertEqual((count,bounds,flows),(audit['chemistry']['rows'],audit['chemistry']['lt'],audit['dated_exchange_values']))
        self.assertGreaterEqual(count,44124)
        a=evaluate(177138,str(utc()))
        self.assertFalse(a['chemistry']['model_input'])
        self.assertEqual(a['chemistry']['n'],len(series(177138,{})['water_context']['observations']))
        self.assertTrue(a['station_archive']['only_station_centres'])
        self.assertIn('total_phosphorus',a['chemistry']['analytes'])
        self.assertNotIn('chemistry',evaluate(177138,'2022-06-05'))
        self.assertNotIn('water_exchange',evaluate(75,'2022-06-05'))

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

    def test_weather_midnight(self):
        from unittest.mock import patch
        from modules.outlook import live,power
        now=dt.datetime(2026,12,31,0,5,tzinfo=dt.timezone.utc)
        old=dict(checked_at=now.timestamp()-600,power=dict(issued='2026-12-30'),status={'power':'up_to_date'})
        with tempfile.TemporaryDirectory()as tmp, patch.object(live,'utc',return_value=now.date()), patch.object(live.time,'time',return_value=now.timestamp()), patch.object(live,'cached',return_value=old), patch.object(live,'persist'), patch.object(live,'optical',return_value=([],'no_scene')), patch.object(live,'temperature',return_value=([],'no_scene')), patch.object(power,'online',return_value={'issued':'2026-12-31'})as api:
            for key in [1414,1401]:
                with patch.object(live,'read',side_effect=lambda k:{}if k=='power-anomalies'else read(k)):
                    r=live.refresh(key,Path(tmp),True)
                    self.assertEqual(r['power']['issued'],'2026-12-31')
                    self.assertEqual(r['status']['power'],'updated')
            self.assertEqual(api.call_count,2)
            old['checked_at']=now.timestamp()-10
            live.refresh(1414,Path(tmp),True)
            self.assertEqual(api.call_count,2)

    def test_weather_tail(self):
        from unittest.mock import patch
        from modules.outlook import power
        with tempfile.TemporaryDirectory()as tmp:
            p=Path(tmp)/'1414.npz'
            m=dict(start='2026-11-01',end='2026-11-30',point=[35.5,32.8],source=['one'])
            a=np.full((30,7),5.)
            a[-1,0]=np.nan
            np.savez_compressed(p,meta=json.dumps(m),data=a)
            b=np.full((22,7),6.)
            b[-2,1]=np.nan
            with patch.object(power,'fetch',return_value=(dict(point=[35.5,32.8],source=['two']),b))as api:
                self.assertTrue(power.refresh_tail(None,'1414',p,'2026-12-01'))
                self.assertFalse(power.refresh_tail(None,'1414',p,'2026-12-01'))
                self.assertEqual(api.call_count,1)
            meta,data=power.station(p)
            self.assertEqual(meta['end'],'2026-12-01')
            self.assertEqual(data.shape,(31,7))
            self.assertEqual(data[-2,1],5.)
            self.assertEqual(data[-2,0],6.)
            self.assertEqual(data[0,1],5.)
            original=p.read_bytes()
            with patch.object(power,'fetch',return_value=(dict(point=[0,0],source=['two']),b)):
                with self.assertRaises(ValueError):power.refresh_tail(None,'1414',p,'2026-12-02')
            self.assertEqual(original,p.read_bytes())

    def test_profiles_and_levels(self):
        d=read('hydrology')
        profiles=read('contrasts')
        self.assertEqual(d['profiles']['rows'],sum(len(a)for a in profiles.values()))
        r=evaluate(805,str(utc()))
        self.assertEqual(len(r['paired_depths']),80)
        self.assertIn('station_location',r)
        self.assertEqual(r['station_location'],dict(station='21VASWCB-4AROA022.52',datum='NAD83',lat=36.5692,lon=-78.3456))
        self.assertEqual(r['additional_site'][:2],read('more-lakes')['805'][:2])
        self.assertNotEqual(r['additional_site'][:2],[r['station_location'][k] for k in ('lat','lon')])
        # John H. Kerr Reservoir now has a GLCD history. Distinguish that
        # independent series from the 80 temperature profiles at WQP sites.
        from unittest.mock import patch
        from modules.outlook import secondary
        self.assertNotIn('805',read('lakes'))
        self.assertEqual(read('more-lakes')['805'][3],'John H. Kerr Reservoir')
        self.assertIn('805',read('GLCD-archive'))
        with zipfile.ZipFile(DATA/'AlgaDoc-GLCD.zip') as z:
            x=np.frombuffer(z.read('805'),'<f4').reshape(3,-1).T
        self.assertTrue(np.all(np.diff(x[:,0])>0))
        self.assertEqual(len(x),r['glcd_outlook']['days'])
        self.assertEqual(iso(x[-1,0]),r['glcd_outlook']['end'])
        self.assertGreaterEqual(x[-1,0],day('2023-01-01'))
        ref=x[(x[:,0]>=day('2002-01-01'))&(x[:,0]<day('2017-01-01')),1]
        self.assertEqual(len(r['windows']),2)
        for w in r['windows']:
            self.assertEqual(w['status'],'ok')
            self.assertEqual(w['product'],'GLCD250-MOD')
            self.assertAlmostEqual(w['p80'],float(np.percentile(ref.astype(float),80)),places=4)
        # Remove only the satellite archive. Depths alone must never issue a forecast.
        with patch.object(secondary,'read',side_effect=lambda k:{} if k=='GLCD-archive' else read(k)):
            profile_only=evaluate(805,str(utc()))
        self.assertEqual(profile_only['paired_depths'],r['paired_depths'])
        self.assertFalse(any(w['status']=='ok' for w in profile_only['windows']))
        self.assertNotIn('paired_depths',evaluate(805,'2022-06-05'))
        for a in profiles.values():
            for r in a:self.assertAlmostEqual(r['upper_c']-r['lower_c'],r['delta_c'],places=4)
        levels=read('levels')['lakes']
        self.assertEqual(d['levels']['lakes'],len(levels))
        self.assertEqual(d['levels']['rows'],sum(len(t['rows'])for a in levels.values()for t in a['series']))
        self.assertNotIn('level_tracks',evaluate(int(next(iter(levels))),'2022-06-05'))
        for a in levels.values():
            for t in a['series']:
                if t['latest_change']:
                    x,y=t['rows'][-2:]
                    self.assertEqual(x[2]+1,y[2])
                    self.assertAlmostEqual(t['latest_change'][3],y[4]-x[4],delta=.011)
                    self.assertEqual(t['latest_change_provisional'],bool(x[6] or y[6]))

    def test_aqua_targets(self):
        from modules.outlook.aqua_model import target
        spec=read('aqua-trial')
        for i,rows in read('aqua-next').items():
            for row in rows:
                h=row['lead']
                r=spec[str(h)]
                self.assertTrue(r['enabled'])
                self.assertGreater(r['geographic']['gain_ci95'][0],0)
                self.assertGreaterEqual(r['geographic']['blocks'],8)
                self.assertGreaterEqual(row['history'],3)
                t=day(row['issued'])
                self.assertEqual(target(t,h),day(row['start']))
                self.assertEqual(day(row['end'])-day(row['start']),7)
                self.assertTrue(t+h<=day(row['start'])+3<=t+h+6)
                self.assertTrue(9<=t-day(row['input_date'])<=30)
                self.assertEqual(row['season_checked'],iso(day(row['start'])+3)[5:7] in r['checked_months'])
        self.assertNotIn('aqua_outlook',evaluate(1414,'2022-06-05'))

    def test_sampling_depth(self):
        from modules.outlook.layers import layer
        for args,want in [((0,'m'),'shallow'),(('0','ft'),'shallow'),((3,'ft'),'shallow'),
                         ((4,'feet'),'deep'),((200,'m'),'deep'),(('','m'),'unknown'),
                         ((0,'m',5),'mixed'),((1,'m',0),'unknown'),((2,''),'unknown'),
                         (('','m',None,'bottom'),'deep'),(('','m',None,'surface'),'shallow')]:
            self.assertEqual(layer(*args),want)
        d=read('temperature-layers')
        garda={a['layer']:a for a in d['1282'] if a['source']=='ARPAV Base'}
        self.assertIn('shallow',garda)
        self.assertIn('deep',garda)
        self.assertNotEqual(garda['shallow']['depth'],garda['deep']['depth'])
        self.assertTrue(any(r['layer']=='deep' for r in d['870']))
        self.assertTrue(any(r['layer']=='shallow' for r in d['870']))
        self.assertNotIn('temperature_layers',evaluate(1282,'2021-10-01'))
        with zipfile.ZipFile(DATA/'AlgaDoc-field-samples.zip')as z:
            for key in z.namelist():
                for r in json.loads(z.read(key)):
                    if r['metric']!='temperature':continue
                    if r['depth_top_m'] and float(r['depth_top_m'])>1:
                        self.assertNotEqual(layer(r['depth_top_m'],'m',r['depth_bottom_m'],r['sampling']),'shallow')
        layers=read('coverage')['metrics'][0]['layers']
        self.assertEqual(set(a['key']for a in layers),{'satellite','shallow','mixed','deep','unknown'})

    def test_filter_reports_are_aggregate_only(self):
        item=read('coverage')['metrics'][12]['pressure_reports']
        self.assertEqual(sum(q['site_days']for q in item['systems']),item['records'])
        self.assertEqual(item['clogging_labels'],0)
        self.assertFalse(item['model_input'])
        self.assertEqual(item['linked_lakes'],0)

        self.assertEqual([a['source_hydrolakes_id'] for a in item['source_waterbodies']],['110704'])
        lake=evaluate(110704,str(utc()))
        relation=lake['water_supply_link']
        self.assertEqual(relation['system_id'],'00304')
        self.assertEqual(relation['matched_raw_filter_pairs'],0)
        self.assertFalse(relation['model_input'] or relation['outlet_observations_are_ambient'])
        self.assertNotIn('water_supply_link',evaluate(110704,'2022-06-05'))

    def test_glcd_part_three_alignment(self):
        from modules.outlook.part3 import SOURCE,DOI
        from modules.outlook.secondary import source
        with zipfile.ZipFile(SOURCE)as z:
            meta=json.loads(z.read('AlgaDoc-manifest.json'))
        self.assertEqual(meta['doi'],DOI)
        self.assertGreaterEqual(len(meta['files']),856)
        for k,record in meta['files'].items():
            self.assertIn(k,read('GLCD-archive'))
            self.assertTrue(k in read('lakes') or k in read('more-lakes'))
            self.assertGreater(int(k),2000)
            d=np.frombuffer(source().read(k),'<f4').reshape(3,-1)[0]
            self.assertTrue(np.all(np.diff(d)>0))
            self.assertEqual(int((d>=day('2023-01-01')).sum()),record['recent'])
            self.assertEqual(iso(d[-1]),record['last'])
            self.assertEqual(read('observation-index')[k]['glcd']['n'],record['recent'])

    def test_modelled_currents_are_not_observations(self):
        site=evaluate(1261,str(utc()))['hydrodynamics']
        self.assertEqual(site['type'],'modelled')
        self.assertIsNone(site['run_initialization_utc'])
        self.assertFalse(site['model_input'])
        self.assertNotIn('hydrodynamics',evaluate(1261,'2022-08-15'))
        for model,v in site['models'].items():
            if model=='simstrat':continue
            self.assertEqual(v['unit'],'m/s')
            self.assertLessEqual(v['snap_distance_m'],500)
            for r in v['days']:
                self.assertGreater(r['date'],site['as_of'])
                a=[s for s in v['series']if s[0][:10]==r['date']]
                self.assertEqual(r['count'],len(a))
                self.assertAlmostEqual(float(np.mean([np.hypot(x,y)for _,x,y in a])),r['mean_speed_ms'],places=4)

    def test_oc3_transition_and_imagery_lag(self):
        from modules.outlook.oc3_alerts import load as load_oc3,build as pairs,TEST
        r=read('OC3-alerts');assert not r['operational']
        sites=load_oc3()
        self.assertEqual(len(sites),r['eligible_lakes'])
        for lag in (1,3):
            for lead in (1,2,3):
                data=pairs(sites,lead,lag)
                selected=data[(data[:,2]>=TEST)&(data[:,3]==1)]
                self.assertTrue((selected[:,5]>=lead*24).all() and (selected[:,5]<(lead+1)*24).all())
                self.assertTrue((data[:,6]>=lag*24).all())
                for i,_,issue,*_ in selected:
                    tile,series,threshold=sites[str(int(i))]
                    b=dict(series[:,:2])
                    self.assertLessEqual(b[issue+lead-1],threshold)
                    self.assertGreater(b[issue+lead],threshold)
                entry=r['results'][f'lag{lag*24}_lead{lead*24}']
                for part in entry.values():
                    for s in part.values():
                        self.assertEqual(len(selected),s['excluded_events']+s['true_alerts']+s['missed'])
                        self.assertEqual(s['false_alerts']+s['true_alerts']+s['unverified_alerts'],s['all_alerts'])

    def test_alpine_refresh_keeps_archive_immutable(self):
        from modules.outlook.alpine_live import scan,extend
        from unittest.mock import patch
        import time
        fixture=dict(location={'key':'x'},series={'chla':dict(end='2024-01-01',n=2,months=1,satellite='sentinel3',
            source='https://eawagrs.s3.eu-central-1.amazonaws.com/alplakes/metadata/sentinel3/x/chla.json')})
        rows=[dict(k='OC3_chla_S3A_20240201T090000_x.tif',dt='20240201T090000',r='True',vp=4,p=10,
                  mean=1.1,min=.2,max=5,p10=.5,p90=2.5)]
        with patch('modules.outlook.alpine_live.requests.get')as request:
            response=request.return_value.__enter__.return_value
            response.status_code=200
            response.iter_content.return_value=[json.dumps(rows).encode()]
            a,status=scan(fixture,None,time.monotonic()+20,'2024-02-03')
            self.assertEqual(status['chla'],'updated')
            b,status=scan(fixture,a,time.monotonic()+20,'2024-02-03')
            self.assertEqual(request.call_count,1)
            response.status_code=503
            c,status=scan(fixture,b,time.monotonic()+20,'2024-02-04')
            self.assertEqual(status['chla'],'source_unavailable')
        new=extend(fixture,dict(alpine=c))['series']['chla']
        self.assertEqual((new['n'],new['months'],new['end']),(3,2,'2024-02-01'))
        self.assertEqual(fixture['series']['chla']['n'],2)
        self.assertEqual(extend(dict(fixture,series=dict(chla=new)),dict(alpine=c))['series']['chla']['n'],3)

    def test_alplakes_archive_and_algorithm_boundaries(self):
        from modules.outlook import live
        import hashlib
        meta=read('alpine');idx=read('alpine-index')
        self.assertGreaterEqual(meta['lakes'],55)
        self.assertEqual(meta['archive_sha256'],hashlib.sha256((DATA/'AlgaDoc-alpine.zip').read_bytes()).hexdigest())
        for i in ('1261',):
            item=evaluate(int(i),str(utc()))
            self.assertEqual(item['alpine']['series'],idx[i]['series'])
            self.assertNotIn('alpine',evaluate(int(i),'2022-05-10'))
            data=live.series(int(i),{})
            self.assertEqual(data['alpine_columns'],meta['columns'])
            for key,row in data['alpine'].items():
                self.assertEqual(row['rows'][-1],idx[i]['series'][key]['latest'])
                self.assertTrue(all(r[0]>='2023-01-01' and r[2]>=max(3,.25*r[3]) for r in row['rows']))
            for w in item['windows']:
                self.assertNotEqual(w.get('product'),'OC3')

    def test_dated_taxa_are_context_only(self):
        from modules.outlook.occurrences import prepare
        index=read('dated-taxa')
        self.assertEqual(index,prepare())
        self.assertGreaterEqual(index['totals']['lakes'],379)
        self.assertEqual(index['totals']['records'],sum(v['records']for v in index['lakes'].values()))
        book=json.loads((ROOT/'design/globe/assets/AlgaDoc-outlook.json').read_bytes())
        self.assertEqual(index['lakes'],book['taxon_by_lake'])
        for k,marker in index['markers'].items():
            self.assertIn(k,book['catalogue'])
            row=evaluate(int(k),str(utc()))
            self.assertEqual(row['lake_id'],int(k))
            if k in index['lakes']:
                result=row['taxon_summary']
                self.assertFalse(result['model_input'])
                self.assertEqual(result['taxa'],len(set(result['codes'])))
                self.assertEqual(set(result['attribution']),set(result['sources']))
                self.assertNotIn('taxon_summary',evaluate(int(k),'2022-06-05'))

    def test_glcd_archive_update_is_separate(self):
        from unittest.mock import patch
        report=read('GLCD-history')
        issued=report['issued']
        with patch('modules.outlook.forecast.utc',return_value=dt.date.fromisoformat(issued)):
            sample=evaluate(1414,issued)
        c=read('support')['counts']
        for w in sample['glcd_outlook']['windows']:
            lead=str(w['lead'])
            r=w['archive_update']
            self.assertEqual(w['rolling_baseline'],r['season'])
            self.assertEqual(w['p80'],r['p80'])
            self.assertLessEqual(r['latest'],'2024-12-31')
            if not w['primary']:
                self.assertNotEqual(sample['windows'][int(lead=='30')].get('product'),'GLCD250-MOD')
            self.assertFalse(report[lead]['cross_product']['enabled'])
            self.assertEqual(sum(c.get('glcd_2023_'+k+'_'+lead,0) for k in ('primary','additional')),report[lead]['using_post2022'])
        self.assertNotIn('glcd_outlook',evaluate(1414,'2022-04-04'))

    def test_seasonal_archive_age_and_named_sites(self):
        for lake,expected in ((1180,255),(162603,4)):
            info=evaluate(lake,str(utc()))
            aux=info['toxin_monitoring']
            self.assertEqual(aux['n'],expected)
            self.assertFalse(aux['sample_gps'])
            self.assertFalse(aux['model_input'])
            self.assertNotIn('station_location',info)
        self.assertEqual(sum(read('test-index')[i]['censored']for i in ('1180','162603')),241)
        for w in evaluate(1414,str(utc()))['windows']:
            if w.get('mode')!='season':continue
            audit=w['history_check']
            self.assertIsNone(audit['live_score'])
            self.assertEqual(day(str(utc()))-day(audit['last_archive_day']),audit['age_days'])
            self.assertEqual(audit['minimum_days'],2)
            self.assertLess(audit['auc_gap'],audit['auc_60'])
        self.assertNotIn('history_check',evaluate(1414,'2022-04-04')['windows'][0])

    def test_cci_season_check(self):
        audit=read('season-check')
        issued=audit['issued']
        self.assertEqual(issued,read('support')['issued'])
        from unittest.mock import patch
        with patch('modules.outlook.forecast.utc',return_value=dt.date.fromisoformat(issued)):
            sample=evaluate(1414,issued)
        for w in sample['windows']:
            h=str(w['lead'])
            outcome=audit['temperature'+h]
            pred=w.get('water_forecasts',{}).get('temperature',{})
            if not outcome['prior_weather_ok']:
                self.assertNotEqual(pred.get('source'),'NASA POWER')
                if read('water-weather')['temperature'+h]['enabled'] and issued in read('power-anomalies').get('1414',{}):
                    ref=w['temperature_reference']
                    self.assertEqual(ref['seasonal_mae'],outcome['season_geographic']['seasonal'])
                    self.assertTrue(-2<=ref['value']<=45)
                    self.assertNotIn('input_date',ref)
            if pred.get('source')=='NASA POWER':
                self.assertTrue(outcome['prior_weather_ok'])
                self.assertNotIn('temperature_reference',w)

    def test_monthly_water_coverage(self):
        with (DATA/'AlgaDoc-periods.csv').open(encoding='utf-8-sig')as f:
            a=list(csv.DictReader(f))
        c=read('support')['counts']
        g=read('growth')
        self.assertEqual(g['catalogue']['current'],len(a))
        self.assertEqual(len(a),len({r['HydroLAKES']for r in a}))
        self.assertEqual(sum(int(r['since_2023_days'])for r in a),g['dates']['current']['lake_days'])
        self.assertEqual(sum(int(r['new_lake_days'])for r in a),g['dates']['added']['lake_days'])
        self.assertEqual(sum(bool(r['last'])for r in a),c['observed_since_2023'])
        self.assertEqual(sum(bool(r['last'])and day(g['issued'])-day(r['last'])<=30 for r in a),c['water_le30'])
        self.assertEqual(sum(int(r['temperature_14'])for r in a),c.get('temperature_14',0))
        for h in ('14','30'):
            self.assertEqual(sum(int(r['aqua'+h])for r in a),c.get('aqua_temperature_'+h,0))
            self.assertEqual(g['forecasts'][h]['aqua_temperature']['lakes'],c.get('aqua_temperature_'+h,0))
        for r in a:
            months=[int(v)for k,v in r.items() if k.startswith('20')]
            self.assertEqual(sum(months),int(r['since_2023_days']))
            self.assertEqual(months.count(0),int(r['missing_months']))

    def test_snapshot(self):
        with (DATA/'AlgaDoc-outlook.csv').open(encoding='utf-8-sig') as f:
            rows=list(csv.DictReader(f))
        c=read('support')['counts']
        self.assertEqual(len(rows),len({r['hydrolakes']for r in rows}))
        self.assertEqual(len(rows),c['fresh_any']+c['season_only']+c.get('enso_without_recent',0)+c['unavailable'])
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
