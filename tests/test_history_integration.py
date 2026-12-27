import importlib.util
import unittest
from datetime import date, datetime, timezone, timedelta
from modules.weather.history.window_math import aggregate, prior_reference, SCALARS
from modules.weather.history_analysis.analysis import Archive, Hour, historical_context

UTC=timezone.utc


class SharedMathTests(unittest.TestCase):
    def test_baseline_strict_complete_month_hour_and_equal_years(self):
        end=datetime(2020,2,15,9,tzinfo=UTC)
        def get(t,h):
            v=10 if t.year==2017 else 20 if t.year==2018 else 90
            if t.year==2019 and t.day==4:v=None
            if t.hour==10 and v is not None:v+=100
            return {k:v for k in SCALARS}
        cache={}
        a=prior_reference(get,end,24,2017,cache)["air_temp_c"]
        b=prior_reference(get,end.replace(hour=10),24,2017,cache)["air_temp_c"]
        self.assertEqual(a["reference_median"],15)
        self.assertEqual(a["comparison_years"],2)
        self.assertEqual(a["complete_days_by_year"],{"2017":28,"2018":28,"2019":27})
        self.assertEqual(b["reference_median"],115)
        self.assertNotIn("2020",a["complete_days_by_year"])

    def test_shared_wind_and_missing(self):
        rows=[dict(air_temp_c=1,wind_m_s=0,wind_from_deg=None,precip_mm=0,shortwave_w_m2=0) for _ in range(24)]
        a=aggregate(rows,24)
        self.assertEqual(a["vector_hours"],24)
        self.assertEqual(a["moving_vector_hours"],0)
        self.assertEqual(a["status_by_field"]["wind_from_deg"],"undefined_resultant")
        self.assertEqual(a["summary"]["precip_mm"],0)
        rows[0]["wind_m_s"]=1
        self.assertEqual(aggregate(rows,24)["status_by_field"]["wind_from_deg"],"missing")

    @unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("numpy","scipy","matplotlib")),"optional research dependencies")
    def test_future_label_separation_and_exact_seven_day_pairs(self):
        from modules.weather.history_analysis.research import build_tables, grouped_interval
        import numpy as np
        end=datetime(2020,1,1,tzinfo=UTC)
        rows={end-timedelta(hours=i):Hour((20,2,180,0,100),datetime(2026,1,1,tzinfo=UTC)) for i in range(1,169)}
        archive=Archive("kinneret","kinneret-tal-a",(32.82058,35.58735),(32.75,35.5),"era5",rows)
        events=[{"event":str(end.date()+timedelta(days=n)),"cutoff":end+timedelta(days=n),
                 "biomass_normalized":v} for n,v in ((0,0.0),(7,.1),(21,.4))]
        feat,labels,_=build_tables(events,archive)
        self.assertEqual(labels[0]["next_week_biomass_normalized"],.1)
        self.assertIsNone(labels[1]["next_week_biomass_normalized"])
        self.assertIsNone(labels[2]["delta_from_previous_week"])
        self.assertFalse(any("biomass" in k or "next_week" in k for k in feat[0]))
        self.assertEqual(feat[0]["precip_mm_24h"],0)
        self.assertIsNone(feat[0]["wind_m_s_anomaly_24h"])
        x=np.arange(20,dtype=float);y=x[::-1];years=np.repeat(np.arange(2000,2005),4)
        self.assertEqual(grouped_interval(x,y,years,n_boot=10),grouped_interval(x,y,years,n_boot=10))
