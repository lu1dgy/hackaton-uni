"""Deterministic checks against actual AlgaDoc measurements and cached STAC/COG bytes only."""
import collections
import csv
import datetime as dt
import gzip
import importlib
import io
import json
import math
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode=True
series=importlib.import_module('AlgaDoc-series')
c=importlib.import_module('AlgaDoc-campaign')
s,op,q,t=series.s,series.op,series.q,series.t
Offline=importlib.import_module('AlgaDoc-tests').Offline
import numpy as np
import shapely

def src(path):
    return json.loads(gzip.decompress(path.read_bytes()))

def published_lake(raw):
    return int(raw['hydrolakes']),raw['satellite_date_utc']

def get_raw(rel):
    if rel.startswith('optical/'):
        f=op.CACHE/rel[8:]
    elif rel.startswith('research/'):
        f=op.RAW/rel[9:]
    else:
        raise ValueError('release_path')
    return src(f) if f.name.endswith('.gz') else c.read(f)


class Quality(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h=src(series.DEST)
        cls.a=c.read(series.AUDIT)
        cls.utc=dt.datetime.fromisoformat(cls.h['snapshot_utc'])
        cls.p=list(csv.DictReader(io.StringIO(gzip.decompress(series.PAIRS.read_bytes()).decode())))
        cls.raw=src(series.SAMPLES)['rows']
        cls.lakes={a['hydrolakes']:a for a in cls.h['lakes'] if a['days']}
        cls.by={(i,row['date']):row for i,l in cls.lakes.items() for row in l['days']}
        cls.plan=c.read(c.PLAN)
        cls.fields={r['id']:r for r in cls.raw}
        cls.fresh={i:l for i,l in cls.lakes.items() if l['polygon'].startswith('optical/AlgaDoc-stage2/')}
        cls.geometry={i:get_raw(l['polygon']) for i,l in cls.lakes.items() if i in
                      {int(p['hydrolakes']) for p in cls.p} or i in cls.fresh}

    def test_frozen_field(self):
        self.assertEqual(self.utc.date().isoformat(),self.h['as_of'])
        self.assertLessEqual(self.utc,s.now())
        self.assertEqual(len(self.raw),self.a['station_audit']['rows'])
        self.assertEqual(len(self.fields),len(self.raw))
        self.assertEqual(op.digest(series.SAMPLES.read_bytes()),self.plan['stations_sha256'])
        for f in self.raw:
            self.assertLessEqual(op.DAY(f['date']),self.utc.date())
            self.assertLessEqual(dt.datetime.fromisoformat(f['observed_by_utc']),self.utc)
            if f['available_utc']:self.assertLessEqual(dt.datetime.fromisoformat(f['available_utc']),self.utc)
            self.assertGreaterEqual(float(f['value']),0)
            self.assertTrue(math.isfinite(float(f['value'])))
            if f['dataset']!='WQP':self.assertIn(f['license'],s.ALLOWED)

    def test_snapshot_and_gaps(self):
        self.assertFalse(self.h['issues'])
        self.assertEqual(len(self.by),self.h['stats']['lake_days'])
        self.assertEqual(self.a['stats'],self.h['stats'])
        for (i,d),r in self.by.items():
            self.assertLessEqual(op.DAY(d),self.utc.date())
            self.assertGreaterEqual(r['coverage'],.1)
            self.assertGreaterEqual(r['cells'],20)
            self.assertGreaterEqual(r['sd'],0)
            for k,v in zip(series.KEYS,('change','season',None,'recent')):
                if v:
                    self.assertEqual(r[k] is None,v in r['gaps'])
                    if r[k] is not None:
                        self.assertGreaterEqual(r['support'][v][0],20)
                        self.assertGreaterEqual(r['support'][v][1],.1)
            used=[*r['recent_dates'],*(x for group in r['season_dates'].values() for x in group)]
            self.assertEqual(len(used),len(set(used)))
            self.assertTrue(all(t<d for t in used))
            stamps=[self.by[i,t]['catalog_created']for t in used+[d]]
            self.assertEqual(r['comparisons_created'],max(stamps) if all(stamps) else None)
            if r['comparisons_created']:
                self.assertLessEqual(dt.datetime.fromisoformat(r['comparisons_created']),self.utc)

    def test_original(self):
        h=src(series.BASE)
        self.assertEqual(op.digest(series.BASE.read_bytes()),self.a['comparison']['sha256'])
        for l in h['lakes']:
            if not l['days']:continue
            i=l['hydrolakes']
            self.assertEqual(self.lakes[i]['grid_sha256'],l['grid_sha256'])
            for r in l['days']:
                actual=self.by[i,r['date']]
                for k in ('date','source','scenes','coverage','cells','sd','ndci_median'):
                    self.assertEqual(actual[k],r[k])

    def test_cog(self):
        ids={scene for l in self.fresh.values() for row in l['days'] for scene in row['scenes']}
        catalog={}
        for file in (op.CACHE/'api').glob('AlgaDoc-*.json'):
            obj=c.read(file)
            if obj.get('type')=='FeatureCollection':
                catalog.update({f['id']:f for f in obj['features'] if f['id'] in ids})
        self.assertEqual(ids,set(catalog))
        n=0
        for i,lake in self.fresh.items():
            g,_=op.geometry(i,self.geometry[i])
            self.assertEqual(g['grid_id'],lake['grid_sha256'])
            self.assertEqual(t.resolution(g),lake['reflectance_m'])
            for r in lake['days']:
                obj=get_raw(r['source'])
                d,x,y,coverage,scenes=op.validate(g,obj['frame'],self.utc.date(),obj['grid_sha256'])
                self.assertEqual(d,r['date'])
                self.assertEqual(scenes,r['scenes'])
                a=np.full_like(x,np.nan)
                b=np.full_like(y,np.nan)
                for scene,meta in zip(scenes,obj['metadata'],strict=True):
                    item=catalog[scene]
                    q.usable(item,g,op.DAY(d),op.DAY(d),self.utc.date(),.05)
                    self.assertEqual(meta,{k:item['properties'][k] for k in meta})
                    self.assertLessEqual(dt.datetime.fromisoformat(meta['datetime']),dt.datetime.fromisoformat(meta['created']))
                    self.assertLessEqual(dt.datetime.fromisoformat(meta['created']),self.utc)
                    u,v=t.tile(Offline(),item,g,~np.isfinite(a))
                    keep=np.isfinite(u)&~np.isfinite(a)
                    self.assertTrue(keep.any())
                    a[keep],b[keep]=u[keep],v[keep]
                np.testing.assert_array_equal(x,a)
                np.testing.assert_array_equal(y,b)
                self.assertAlmostEqual(coverage,g['weights'][np.isfinite(a)].sum(),places=7)
                n+=1
        self.assertEqual(n,sum(self.a['campaign'].values()))
        print('COG replay',n,'lake days',len(ids),'distinct scenes',flush=True)

    def test_station_links(self):
        keys=set()
        grids={i:op.geometry(i,feature)[0] for i,feature in self.geometry.items()}
        for r in self.p:
            i,d=published_lake(r)
            key=(r['field_id'],i,d)
            self.assertNotIn(key,keys)
            keys.add(key)
            f=self.fields[r['field_id']]
            self.assertEqual((i,r['station'],r['field_date_local']),(f['hydrolakes'],f['station'],f['date']))
            self.assertEqual(self.geometry[i]['attributes']['Hylak_id'],i)
            p=shapely.Point(f['lon'],f['lat'])
            count=sum(shapely.Polygon(ring).contains(p) for ring in self.geometry[i]['geometry']['rings'])
            self.assertEqual(count%2,1)
            row=self.by[i,d]
            g=grids[i]
            self.assertEqual(g['grid_id'],r['grid_sha256'])
            self.assertEqual(row['scenes'],r['scenes'].split('|'))
            for k in series.KEYS:
                self.assertEqual(str(row[k]) if row[k] is not None else '',r[k])
            if f['dataset']=='WQP':
                self.assertTrue(all(r[k]=='' for k in ('field_chl_ug_L','lon','lat','site','method')))
            else:
                self.assertEqual(float(r['field_chl_ug_L']),float(f['value']))
            if r['center_status']=='valid_center':
                col,rr=int(r['col0']),int(r['row0'])
                ids=np.flatnonzero(g['mask'])
                idx=int(np.flatnonzero(ids==rr*g['mask'].shape[1]+col)[0])
                obj=get_raw(row['source'])
                frame=obj['frame'] if isinstance(obj,dict) else next(z for z in obj if z[0]==d)
                self.assertAlmostEqual(frame[1][idx],float(r['grid_ndci']),delta=.00000051)
                self.assertEqual(int(g['mask'][rr,col]),1)
                w,so,e,n=g['bounds']
                self.assertLessEqual(abs(g['xs'][idx]-f['lon']),(e-w)/(2*g['mask'].shape[1])+1.e-10)
                self.assertLessEqual(abs(g['ys'][idx]-f['lat']),(n-so)/(2*g['mask'].shape[0])+1.e-10)
            else:
                self.assertEqual(r['grid_ndci'],'')
        self.assertEqual(len(keys),self.a['linked']['pairs'])

    def test_timing(self):
        for r in self.p:
            f=self.fields[r['field_id']]
            d=op.DAY(r['satellite_date_local'])
            self.assertLessEqual(abs((d-op.DAY(f['date'])).days),1)
            self.assertEqual((d-op.DAY(f['date'])).days,int(r['delta_local_days']))
            times=[dt.datetime.fromisoformat(r['scene_time_utc_'+k]) for k in ('min','max')]
            self.assertLessEqual(max(times),self.utc)
            self.assertEqual({x.date().isoformat() for x in times},{r['satellite_date_utc']})
            if s.local_zone(f):
                self.assertEqual({x.astimezone(s.local_zone(f)).date() for x in times},{d})
            if r['sample_time_utc']:
                sample=dt.datetime.fromisoformat(r['sample_time_utc'])
                self.assertLessEqual(sample,self.utc)
                self.assertEqual(r['all_scenes_within_24h']=='1',max(abs(x-sample) for x in times)<=dt.timedelta(days=1))
                if r['strict_pre_sample']=='1':
                    self.assertLess(max(times).date(),sample.date())
                    self.assertLessEqual(dt.datetime.fromisoformat(r['comparisons_created']),sample)
            else:
                self.assertEqual(r['all_scenes_within_24h'],'')
                self.assertFalse(int(r['strict_pre_sample']))
            if not r['available_utc'] or not r['comparisons_created']:
                self.assertFalse(r['earliest_known_joint_utc'])
            else:
                joint=dt.datetime.fromisoformat(r['earliest_known_joint_utc'])
                self.assertLessEqual(joint,self.utc)
                self.assertTrue(all(dt.datetime.fromisoformat(r[k])<=joint for k in ('available_utc','comparisons_created')))

    def test_budget_and_jobs(self):
        ids=self.plan['order']
        self.assertEqual(len(set(ids)),len(ids))
        self.assertFalse(set(ids).intersection(self.plan['blocked']))
        self.assertFalse(set(ids).intersection(q.RESERVED))
        old=c.read(s.WORK/'AlgaDoc-suspended.json')
        self.assertFalse(set(ids).intersection(old['order'][:110]))
        self.assertEqual(self.plan['auto_order_sha256'],op.digest(op.pack(old['order'])))
        self.assertEqual(c.read(c.BRIDGE)['suspended_sha256'],op.digest((s.WORK/'AlgaDoc-suspended.json').read_bytes()))
        spend=c.read(c.TRAFFIC)
        self.assertLessEqual(spend['received'],spend['charged'])
        self.assertLessEqual(spend['charged'],250000000)

    def test_reproducible_import(self):
        series.generate(verify=True)


if __name__=='__main__':
    sys.addaudithook(series.guard)
    unittest.main(verbosity=2)
