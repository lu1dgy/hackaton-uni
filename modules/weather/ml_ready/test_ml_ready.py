import csv
import gzip
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from .build import ROOT, KEY, PINNED, build, iolr, sha, split, water_features
from .satellite import validate, asof, load, utc

class TestMLReady(unittest.TestCase):
    def setUp(self):
        self.data=iolr(ROOT/"history/dataset_ecolevol.csv")
        self.s={"reservoir_id":"kinneret","site_id":"kinneret-tal-a","lat":32.82058,"lon":35.58735,
                "observed_at":"2020-01-01T08:00:00Z","available_at":"2020-01-02T12:00:00Z",
                "metric":"ndci","unit":"1","value":0.1,"valid_pixels":22,"total_pixels":25,
                "area_m2":10000,"scene_id":"S2A_TEST_ONLY","source":"https://earth-search.aws.element84.com/test-only"}
        # Synthetic unit fixture only; never written into tracked dataset.
    def test_source(self):
        self.assertEqual(len(self.data),1096)
        self.assertEqual(sum(r[KEY] is not None for r in self.data.values()),659)
        self.assertEqual(sum(r[KEY]==0 for r in self.data.values()),74)
        self.assertEqual(sha(ROOT/"history/dataset_ecolevol.csv"),PINNED["iolr"])
    def test_no_future_mutation(self):
        d=date(2010,6,3)
        baseline=water_features(self.data,d,7)
        modified={s:dict(r) for s,r in self.data.items()}
        for s,r in modified.items():
            if s>=d-timedelta(days=7):
                r.update({k:0.999 for k in r})
        self.assertEqual(baseline,water_features(modified,d,7))
    def test_exact_lag_and_delay(self):
        d=date(2000,2,3)
        self.assertIsNone(water_features(self.data,d,7)["microcystis_lag_7d"])
        self.assertEqual(water_features(self.data,d,7)["microcystis_lag_14d"],self.data[d-timedelta(days=14)][KEY])
        self.assertEqual(water_features(self.data,d,0)["microcystis_lag_7d"],self.data[d-timedelta(days=7)][KEY])
    def test_split(self):
        self.assertEqual(split(date(2012,12,27),date(2013,1,3)),"purged_boundary")
        self.assertEqual(split(date(2016,12,29),date(2017,1,5)),"purged_boundary")
    def test_satellite_actual_availability(self):
        s=validate(self.s)
        self.assertIsNone(asof([s],utc("2020-01-02T00:00:00Z")))
        self.assertEqual(asof([s],utc("2020-01-03T00:00:00Z")),s)
        self.assertIsNone(asof([s],utc("2020-02-01T00:00:00Z")))
    def test_same_day_not_at_midnight(self):
        s=validate(self.s)
        self.assertIsNone(asof([s],utc("2020-01-01T00:00:00Z")))
    def test_bad_satellite(self):
        for change in ({"lat":32.82},{"lon":35.59},{"valid_pixels":19},{"value":float("nan")},
                       {"available_at":"2019-12-31T00:00:00Z"},{"observed_at":"2020-01-01"},
                       {"metric":"biomass"},{"total_pixels":24},{"area_m2":9999},{"site_id":"biva"}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                validate({**self.s,**change})
    def test_envelope_and_reject_sim(self):
        e={"request":{"reservoir_id":"kinneret","lat":32.82058,"lon":35.58735,"as_of":"2020-01-03T00:00:00Z"},
           "water":{"mode":"archive","source_status":"available","observations":[self.s]}}
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"sat.json";p.write_text(json.dumps([e,e,{**e,"water":{**e["water"],"mode":"simulation"}}]))
            rows, rejected=load([p])
            self.assertEqual(len(rows),1);self.assertEqual(len(rejected),1)
    def test_conflicting_scene(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"sat.csv"
            with p.open("w",newline="") as f:
                w=csv.DictWriter(f,fieldnames=self.s);w.writeheader();w.writerows([self.s,{**self.s,"value":0.2}])
            with self.assertRaises(ValueError): load([p])
    def test_no_backdating_and_first_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"sat.csv"
            with p.open("w",newline="") as f:
                w=csv.DictWriter(f,fieldnames=self.s);w.writeheader();w.writerows([{**self.s,"available_at":"2026-12-27T00:00:00Z"},self.s])
            rows,_=load([p]);self.assertEqual(rows[0]["available_at"],self.s["available_at"])
    def test_real_outputs_reproducible(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            q=build(ROOT/"history/dataset_ecolevol.csv",ROOT/"history_analysis/results/features.csv",
                    ROOT/"history_analysis/results/labels.csv",p)
            existing=Path(__file__).parent/"results"
            self.assertEqual(q["strict_operational_rows"],0)
            self.assertEqual(q["satellite"]["accepted_scenes"],0)
            self.assertEqual(sum(v["target_t7"] for v in q["split_counts"].values()),659)
            for f in p.iterdir():
                self.assertEqual(f.read_bytes(),(existing/f.name).read_bytes(),f.name)
            al=json.loads((p/"feature_allowlists.json").read_text())
            for features in al.values():
                self.assertFalse(set(features)&{"current_biomass_label_only","target_t7","target_delta_t7","target_date","split","event_date"})
            with gzip.open(p/"A_weather.csv.gz","rt") as f:
                rows=list(csv.DictReader(f))
            self.assertEqual(len(rows),1096)
            self.assertEqual(set(rows[0])-{"site_id","event_date"},set(al["weather_only"]))
            self.assertEqual(q["weather_feature_coverage"]["air_temp_c_24h"]["missing"],0)
