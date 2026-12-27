import csv
import json
import math
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from modules.weather.history import core as h
from modules.weather.history.__main__ import acquire, make_windows

D = date(2020,2,29)
RECEIPT="2026-12-27T19:00:00Z"


def payload(start=D,end=D):
    times=[t.strftime("%Y-%m-%dT%H:%M") for t in h.positions(start,end)]
    return {"latitude":32.75,"longitude":35.5,"utc_offset_seconds":0,
            "hourly_units":h.UNITS,"hourly":{"time":times,
            **{k:[v]*len(times) for k,v in zip(h.FIELDS,(20,2,350,1,100))}}}


def event(cutoff):
    return {"event":h.stamp(cutoff),"cutoff":cutoff,"event_source":"test"}


class Response:
    def __init__(self,p): self.p=p
    def __enter__(self): return self
    def __exit__(self,*args): pass
    def read(self): return json.dumps(self.p)


class HistoryTests(unittest.TestCase):
    def test_leap_and_exact_counts(self):
        self.assertEqual(len(list(h.positions(date(2020,1,1),date(2020,12,31)))),8784)
        self.assertEqual(len(list(h.positions(date(2018,1,1),date(2020,12,31)))),26304)
        self.assertEqual(len(list(h.positions(D,D))),24)
        rows,n=h.normalize(payload(),D,D,RECEIPT)
        self.assertEqual(n,24)
        self.assertEqual(rows[0]["time_utc"],"2020-02-29T00:00:00Z")
        self.assertEqual((rows[0]["lat"],rows[0]["cell_lat"]),(32.82058,32.75))

    def test_url(self):
        from urllib.parse import parse_qs,urlsplit
        q=parse_qs(urlsplit(h.request_url(D,D)).query)
        self.assertEqual(q["models"],["era5"])
        self.assertEqual(q["cell_selection"],["nearest"])
        self.assertEqual(q["timezone"],["GMT"])
        self.assertEqual(q["wind_speed_unit"],["ms"])
        self.assertEqual(q["latitude"],["32.82058"])

    def test_gap_and_null_not_zero(self):
        p=payload()
        for v in p["hourly"].values(): del v[3]
        p["hourly"]["precipitation"][0]=None
        rows,n=h.normalize(p,D,D,RECEIPT)
        self.assertEqual(n,23)
        self.assertIsNone(rows[3]["air_temp_c"])
        self.assertIsNone(rows[0]["precip_mm"])
        w=h.window(h.index_rows(rows),event(h.midnight(D)+timedelta(days=1)),24)
        self.assertEqual(w["precip_mm_filled_hours"],22)
        self.assertIsNone(w["sum_precip_mm"])
        self.assertIsNone(w["mean_air_temp_c"])
        self.assertEqual(w["quality"],"incomplete")

    def test_no_future_rain_and_boundary(self):
        d=date(2020,2,28)
        rows,_=h.normalize(payload(d,D),d,D,RECEIPT)
        cutoff=h.midnight(D)+timedelta(minutes=35)
        a=h.window(h.index_rows(rows),event(cutoff),24)
        for row in rows:
            if h.parse(row["time_utc"])>=h.midnight(D): row["precip_mm"]=999
        b=h.window(h.index_rows(rows),event(cutoff),24)
        self.assertEqual(a,b)
        self.assertEqual(b["cutoff_utc"],"2020-02-29T00:00:00Z")
        self.assertEqual(b["sum_precip_mm"],24)

    def test_wind_circular_and_calm(self):
        rows,_=h.normalize(payload(),D,D,RECEIPT)
        for i,r in enumerate(rows): r["wind_from_deg"]=350 if i%2 else 10
        w=h.window(h.index_rows(rows),event(h.midnight(D)+timedelta(days=1)),24)
        self.assertAlmostEqual(w["mean_wind_from_deg"],0)
        for r in rows:r["wind_m_s"]=0
        w=h.window(h.index_rows(rows),event(h.midnight(D)+timedelta(days=1)),24)
        self.assertIsNone(w["mean_wind_from_deg"])
        self.assertEqual(w["wind_vector_hours"],0)

    def test_wind_opposed_and_missing(self):
        rows,_=h.normalize(payload(),D,D,RECEIPT)
        for i,r in enumerate(rows):r["wind_from_deg"]=180 if i%2 else 0
        w=h.window(h.index_rows(rows),event(h.midnight(D)+timedelta(days=1)),24)
        self.assertIsNone(w["mean_wind_from_deg"])
        rows[0]["wind_from_deg"]=None
        w=h.window(h.index_rows(rows),event(h.midnight(D)+timedelta(days=1)),24)
        self.assertEqual(w["direction_quality"],"missing")
        self.assertIsNone(w["mean_wind_from_deg"])

    def test_roundtrip_repeat_offline_and_cold_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls=[]
            def opener(url,timeout):
                calls.append(url);return Response(payload())
            def fail(*a,**kw):raise AssertionError("Network accessed")
            a,meta=h.fetch(D,D,tmp,opener=opener,clock=lambda:h.parse(RECEIPT))
            b,again=h.fetch(D,D,tmp,offline=True,opener=fail)
            self.assertEqual((a,meta),(b,again));self.assertEqual(len(calls),1)
            self.assertEqual(len(h.merge(a,b)),24)
            with self.assertRaises(FileNotFoundError):h.fetch(D+timedelta(days=1),D+timedelta(days=1),tmp,offline=True,opener=fail)
            path=Path(tmp)/"hourly.csv";h.write_csv(path,a,h.COLUMNS)
            self.assertEqual(h.read_weather(path),a)

    def test_wrong_units_duplicate_and_short_array(self):
        for change in ("units","duplicate","short"):
            p=payload()
            if change=="units":p["hourly_units"]={**h.UNITS,"wind_speed_10m":"km/h"}
            if change=="duplicate":p["hourly"]["time"][1]=p["hourly"]["time"][0]
            if change=="short":p["hourly"]["temperature_2m"].pop()
            with self.assertRaises(ValueError):h.normalize(p,D,D,RECEIPT)

    def test_iolr_real_counts(self):
        source=Path(h.__file__).with_name("dataset_ecolevol.csv")
        events=h.read_iolr(source)
        self.assertEqual(len(events),157)
        self.assertEqual(sum(e["biomass_normalized"] is not None for e in events),77)
        self.assertEqual(len([e for e in events if e["cutoff"].year==2020]),53)
        self.assertTrue(all(e["cutoff"].hour==0 for e in events))

    def test_prior_year_only_and_equal_weight(self):
        # Jan 2018 and Jan 2019 plus their warmup; current/future extreme values excluded.
        groups=[]
        for year,temp in ((2018,10),(2019,20),(2020,99),(2021,999)):
            start,end=date(year-1,12,25),date(year,1,31)
            p=payload(start,end);p["hourly"]["temperature_2m"]=[temp]*len(p["hourly"]["time"])
            groups.append(h.normalize(p,start,end,RECEIPT)[0])
        idx=h.index_rows(h.merge(*groups))
        out=h.climatology(idx,event(h.midnight(date(2020,1,10))),168,2018)
        self.assertEqual(out["mean_air_temp_c_prior_years"],2)
        self.assertEqual(out["mean_air_temp_c_prior_month_median"],15)

    def test_site_identity(self):
        rows,_=h.normalize(payload(),D,D,RECEIPT)
        rows[0]["lon"]=35.59
        with self.assertRaises(ValueError):h.index_rows(rows)


if __name__=="__main__":unittest.main()
