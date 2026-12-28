"""Offline tests using real records only. They do not produce training rows."""
import datetime as dt
import gzip
import importlib
import json
import unittest
from unittest.mock import patch
import io
import os
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
import sys

sys.dont_write_bytecode=True
import numpy as np
op=importlib.import_module('AlgaDoc-optical')
q=importlib.import_module('AlgaDoc-queue')
t=q.transport
v=importlib.import_module('AlgaDoc-verify')


class Offline(t.Network):
    def __init__(self):
        pass

    def fetch(self,*args,**kw):
        raise AssertionError('missing local block, test never opens the network')


def replay(obj):
    """Re-read every new scene from pinned COG range bytes. No network fallback."""
    items={}
    wanted={s for a in obj['lakes'] if a['grid_validation']=='recorded' for r in a['days'] for s in r['scenes']}
    for p in (op.CACHE/'api').glob('AlgaDoc-*.json'):
        a=json.loads(p.read_bytes())
        if a.get('type')=='FeatureCollection':
            items.update({r['id']:r for r in a['features'] if r['id'] in wanted})
    op.check(wanted==items.keys(),'missing_stac')
    replayed=0
    for l in obj['lakes']:
        if l['grid_validation']!='recorded':
            continue
        i=l['hydrolakes']
        shared=op.RAW/f'p{i}'
        feature=json.loads(shared.read_bytes()) if shared.is_file() else Offline().polygon(i)
        g,_=op.geometry(i,feature)
        op.check(g['grid_id']==l['grid_sha256'],'polygon_replay')
        for r in l['days']:
            data=json.loads(gzip.decompress((op.CACHE/r['source'].split('/',1)[1]).read_bytes()))
            d,x,b,area,scenes=op.validate(g,data['frame'],op.DAY(obj['as_of']),data['grid_sha256'])
            a=np.full_like(x,np.nan)
            aux=a.copy()
            for j,s in enumerate(scenes):
                item=items[s]
                q.usable(item,g,op.DAY(d),op.DAY(d),op.DAY(obj['as_of']),r['max_tile_degraded_pct'])
                op.check(item['properties']['s2:degraded_msi_data_percentage']==
                         data['metadata'][j].get('s2:degraded_msi_data_percentage',0),'degradation_flag')
                op.check(item['properties']['created']==data['metadata'][j]['created'],'catalog_time_mismatch')
                xx,bb=t.tile(Offline(),item,g,~np.isfinite(a))
                mask=~np.isfinite(a) & np.isfinite(xx)
                a[mask],aux[mask]=xx[mask],bb[mask]
            np.testing.assert_array_equal(a,x)
            np.testing.assert_array_equal(aux,b)
            replayed+=1
    print('Replayed local Sentinel-2 lake-days from original range bytes:',replayed)
    return replayed


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.obj=json.loads(gzip.decompress(op.DEST.read_bytes()))
        cls.files=op.pinned(cls.obj)
        cls.cut=op.DAY(cls.obj['as_of'])
        cls.g,cls.desc,cls.rows=op.inputs(1414,cls.files[1414],cls.cut,[],{})

    def test_fingerprints_and_day(self):
        row=self.rows[-1]
        with self.assertRaisesRegex(ValueError,'grid_fingerprint'):
            op.validate(self.g,row,self.cut,'different')
        with self.assertRaisesRegex(ValueError,'date_outside_cutoff'):
            op.validate(self.g,row,op.DAY(row[0])-dt.timedelta(days=1))
        with self.assertRaisesRegex(ValueError,'geometry_id'):
            op.geometry(9,json.loads((op.RAW/'p1414').read_bytes()))
        with self.assertRaisesRegex(ValueError,'scene_date'):
            op.validate(self.g,(*row[:4],self.rows[0][4]),self.cut)

    def test_reject_shifted_masks_and_coverage(self):
        d,x,b,c,s=self.rows[-2]
        with self.assertRaisesRegex(ValueError,'grid_size'):
            op.validate(self.g,(d,x[:-1],b,c,s),self.cut)
        with self.assertRaisesRegex(ValueError,'coverage_mismatch'):
            op.validate(self.g,(d,x,b,self.rows[0][3],s),self.cut)
        with self.assertRaisesRegex(ValueError,'aux_mask'):
            op.validate(self.g,(d,x,self.rows[0][2],c,s),self.cut)

    def test_season_wrap_and_same_day(self):
        g,desc,rows=op.inputs(982,self.files[982],self.cut,[],{})
        day=op.DAY('2026-12-15')
        recent,seasons=op.windows(day,rows)
        self.assertEqual([f[0] for f in seasons['2023-12-15']],['2023-12-31','2024-01-05'])
        self.assertNotIn('2026-12-15',[f[0] for f in recent])
        self.assertEqual(op.anniversary(op.DAY('2024-02-29'),1),op.DAY('2023-02-28'))
        self.assertEqual(len(seasons),3)

    def test_issued_at(self):
        before=dt.datetime.combine(self.cut,dt.time.min,tzinfo=dt.timezone.utc)
        with self.assertRaisesRegex(ValueError,'timezone_required'):
            op.observed_before(self.desc,before.replace(tzinfo=None))
        self.assertEqual(op.observed_before(self.desc,before),[])
        fresh=next(l for l in self.obj['lakes'] if l['hydrolakes']==9639)
        for r in fresh['days']:
            pub=dt.datetime.fromisoformat(r['comparisons_created'])
            self.assertNotIn(r,op.observed_before(fresh,pub-dt.timedelta(microseconds=1)))
            midnight=dt.datetime.combine(op.DAY(r['date']),dt.time.min,tzinfo=dt.timezone.utc)
            self.assertNotIn(r,op.observed_before(fresh,midnight+dt.timedelta(hours=23,minutes=59)))
            self.assertIn(r,op.observed_before(fresh,max(pub,midnight+dt.timedelta(days=1))))

    def test_unchanged_prefixes(self):
        for i,paths in self.files.items():
            g,desc,rows=op.inputs(i,paths,self.cut,[],{})
            for j,f in enumerate(rows):
                past,_=op.metrics(g,f,rows[:j])
                all_rows,_=op.metrics(g,f,rows)
                self.assertEqual(past,all_rows)
                self.assertTrue(all(d<f[0] for d in all_rows['recent_dates']))
                self.assertTrue(all(d<f[0] for d in sum(all_rows['season_dates'].values(),[])))

    def test_frozen_manifest(self):
        self.assertEqual(self.obj,op.compile_history(self.cut,self.files))

    def test_dedup_real_cache(self):
        paths=self.files[1414]
        problems=[]
        g,desc,rows=op.inputs(1414,paths+[next(p for p in paths if p.name.endswith('_s2'))],self.cut,problems,{})
        self.assertEqual(len(rows),len(self.rows))
        self.assertTrue(problems and all(r['reason'].startswith('duplicate') for r in problems))

    def test_qa_and_gaps(self):
        self.assertTrue(all(r['support']['change'][1]>=.1 for r in self.desc['days'] if r['change_per_day'] is not None))
        self.assertTrue(any('low_common_area' in r['gaps'].values() for l in self.obj['lakes'] for r in l['days']))
        self.assertTrue(any('no_valid_frames' in l['gaps'] for l in self.obj['lakes'] if not l['days']) or
                        all(l['days'] for l in self.obj['lakes']))

    def test_import_in_memory(self):
        """Execute the current integration reader with all Path outputs in memory."""
        from modules.outlook import optical_series as reader
        actual_open=Path.open
        class Bytes(io.BytesIO):
            def close(self):
                outputs[self.file]=self.getvalue()
                super().close()
        def capture(path,mode='r',*args,**kw):
            if not set(mode).intersection('wax+'):
                return actual_open(path,mode,*args,**kw)
            self.assertTrue(path.name.startswith('AlgaDoc-'))
            buf=Bytes()
            buf.file=path.name
            return buf if 'b' in mode else io.TextIOWrapper(buf,encoding=kw.get('encoding') or 'utf-8')
        outputs={}
        with patch.object(Path,'open',capture):
            reader.import_series()
        result=json.loads(outputs['AlgaDoc-optical-audit.json'])
        self.assertEqual(result['days'],self.obj['stats']['lake_days'])
        self.assertEqual(result['metrics'],self.obj['stats']['metrics'])
        imported=json.loads(gzip.decompress(outputs['AlgaDoc-optical-history.json.gz']))
        self.assertEqual(imported,{str(l['hydrolakes']):l for l in self.obj['lakes'] if l['days']})

    def test_global_queue(self):
        by=q.candidates(q.INDEX,self.cut)
        blocked=q.excluded()
        order=q.ordering(by,blocked)
        self.assertFalse(set(order)&q.RESERVED)
        self.assertGreaterEqual(len(q.RESERVED),19)
        for lake in self.obj['lakes']:
            if lake['days'] or lake['hydrolakes'] in q.RESERVED:
                continue
            i=lake['hydrolakes']
            if i not in blocked:
                with tempfile.TemporaryDirectory(prefix='AlgaDoc-test-',dir=op.CACHE) as tmp:
                    with patch.object(q,'base',lambda _:Path(tmp)):
                        grid=q.polygon(Offline(),{'id':i})
                        self.assertEqual(grid['grid_id'],lake['grid_sha256'])
        self.assertEqual(len(order),len(set(order)))
        self.assertEqual(set(order),set(by)-blocked)
        self.assertGreater(len(set(tuple(by[i]['cell']) for i in order[:12])),5)
        self.assertTrue(all(r['fresh']<=str(self.cut) for r in by.values()))
        self.assertTrue(all(int(l['hydrolakes']) not in q.RESERVED for l in self.obj['lakes'] if l['grid_validation']=='recorded'))

    def test_recover_without_network(self):
        # A completed real job repeated with an empty progress record must
        # use cached geometry, searches and validated daily frames.
        net=Offline()
        net.stats={'requests':0}
        i=9639
        with tempfile.TemporaryDirectory(prefix='AlgaDoc-test-',dir=op.CACHE) as tmp:
            with patch.object(q,'PLAN',Path(tmp)/'AlgaDoc-state.json'),redirect_stdout(io.StringIO()):
                state={}
                result=q.process(net,{'id':i},op.DAY('2026-12-27'),state,{'state':state},4,2,1,0)
                self.assertEqual(result,'done')
                last=json.loads(q.PLAN.read_bytes())['state']
                self.assertEqual(last,state)
                self.assertEqual(sum(len(x['accepted']) for x in state['periods'].values()),6)
                self.assertEqual(net.stats['requests'],0)

    def test_degraded_limit_on_real_catalog(self):
        net=Offline()
        g=q.polygon(net,{'id':15892})
        catalog_day=op.DAY('2026-12-27')
        lo=catalog_day-dt.timedelta(days=45)
        rows=net.search(g,lo,catalog_day)['features']
        ok=[item for item in rows if 0<item['properties']['s2:degraded_msi_data_percentage']<=.05
            and item['properties']['eo:cloud_cover']<=85]
        self.assertTrue(ok)
        with self.assertRaisesRegex(ValueError,'qa_degraded'):
            q.usable(ok[0],g,lo,catalog_day,catalog_day,0)
        d,c=q.usable(ok[0],g,lo,catalog_day,catalog_day,.05)
        self.assertGreater(c,.01)
        self.assertLessEqual(d,str(catalog_day))
        with self.assertRaisesRegex(ValueError,'catalog_after_cutoff'):
            q.usable(ok[0],g,lo,catalog_day,op.DAY(d)-dt.timedelta(days=1),.05)

    def test_budget_before_get(self):
        net=Offline()
        net.stats={'charged':t.LIMIT,'received':0,'requests':0}
        net.cap=t.LIMIT
        with self.assertRaises(t.Limit):
            t.Network.fetch(net,op.spatial.S2)
        self.assertLessEqual(json.loads(t.LEDGER.read_bytes())['charged'],665000000)

    def test_independent_recalculation(self):
        v.verify(self.obj)

    def test_replay_cached_ranges(self):
        self.assertEqual(replay(self.obj),sum(len(l['days']) for l in self.obj['lakes'] if l['grid_validation']=='recorded'))


def guard(event,args):
    if event=='open':
        name,mode,flags=args
        if not isinstance(name,int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC):
            if not Path(os.fsdecode(name)).resolve().is_relative_to(op.CACHE.resolve()):
                raise PermissionError('offline tests cannot modify shared files')
    if event in ('socket.connect','socket.getaddrinfo'):
        raise PermissionError('offline tests cannot use the network')


if __name__=='__main__':
    sys.addaudithook(guard)
    unittest.main(verbosity=2)
