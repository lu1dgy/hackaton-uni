"""Synthetic controls only. Optional integration with an unmodified Ilya checkout."""
import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from modules.weather.history_analysis.analysis import (
    Archive, REQUIRED, attach_to_assessment, historical_context, utc, stamp,
)


def row(t, **changes):
    return dict(reservoir_id="kinneret", site_id="kinneret-tal-a", lat=32.82058,
                lon=35.58735, time_utc=stamp(t), air_temp_c=20, wind_m_s=2,
                wind_from_deg=350, precip_mm=1, shortwave_w_m2=100,
                cell_lat=32.75, cell_lon=35.5, model="era5",
                retrieved_at="2026-12-27T20:00:00Z") | changes


def series(end, hours, **changes):
    return [row(end - timedelta(hours=i), **changes) for i in range(hours, 0, -1)]


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "weather.csv"
        self.end = utc("2020-03-01T00:00:00Z")

    def read(self, rows):
        with self.path.open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=sorted(REQUIRED))
            writer.writeheader()
            writer.writerows(rows)
        return Archive.read(self.path, reservoir_id="kinneret", site_id="kinneret-tal-a")

    def test_leap_and_cutoff(self):
        records = series(self.end, 168)
        a = self.read(records)
        original = historical_context(a, "2020-03-01", seasonal=False)
        for w, h in zip(original["windows"], (24, 72, 168)):
            self.assertEqual(w["rows_present"], h)
            self.assertEqual(w["summary"]["precip_mm"], h)
        self.assertEqual(original["windows"][0]["window_start"], "2020-02-29T00:00:00Z")
        a = self.read(records + [row(self.end, precip_mm=999), row(self.end + timedelta(hours=1), precip_mm=999)])
        self.assertEqual(original, historical_context(a, "2020-03-01", seasonal=False))

    def test_three_year_hour_counts_with_padding(self):
        end = utc("2021-01-01T00:00:00Z")
        a = self.read(series(end, 26304 + 168))
        self.assertEqual(len(a.rows), 26472)
        self.assertEqual(sum(t.year == 2020 for t in a.rows), 8784)
        self.assertEqual(sum(2018 <= t.year <= 2020 for t in a.rows), 26304)
        self.assertEqual(a.window(utc("2018-01-01T00:00:00Z"), 168)["rows_present"], 168)

    def test_offset_and_partial_hour(self):
        a = self.read(series(self.end, 168) + [row(self.end, precip_mm=999)])
        h = historical_context(a, "2020-03-01T02:37:00+02:00", seasonal=False)
        self.assertEqual(h["event_at"], "2020-03-01T00:37:00Z")
        self.assertEqual(h["windows"][0]["window_end_exclusive"], stamp(self.end))
        self.assertEqual(h["windows"][0]["summary"]["precip_mm"], 24)

    def test_missing_hour_and_field_never_zero(self):
        records = series(self.end, 24)
        records[0]["air_temp_c"] = ""
        a = self.read(records[:-1])
        w = a.window(self.end, 24)
        self.assertEqual(w["rows_present"], 23)
        self.assertEqual(w["present_by_field"]["air_temp_c"], 22)
        self.assertTrue(all(x is None for x in w["summary"].values()))
        self.assertEqual(w["status_by_field"]["precip_mm"], "missing")

    def test_missing_single_field_and_real_zero(self):
        records = series(self.end, 24, precip_mm=0)
        records[0]["air_temp_c"] = ""
        w = self.read(records).window(self.end, 24)
        self.assertIsNone(w["summary"]["air_temp_c"])
        self.assertEqual(w["summary"]["precip_mm"], 0)

    def test_duplicate_and_wrong_site(self):
        records = series(self.end, 24)
        a = self.read(records + [records[0].copy(), row(self.end, site_id="other")])
        self.assertEqual(len(a.rows), 24)
        with self.assertRaisesRegex(ValueError, "Conflicting duplicate"):
            self.read(records + [records[0] | {"precip_mm": 9}])
        with self.assertRaisesRegex(ValueError, "changed"):
            self.read(records + [row(self.end, cell_lat=32.5)])

    def test_vector_wrap_and_calm(self):
        records = series(self.end, 24)
        for r in records[:12]:
            r["wind_from_deg"] = 10
        w = self.read(records).window(self.end, 24)
        self.assertAlmostEqual(w["summary"]["wind_from_deg"], 0, places=7)
        w = self.read(series(self.end, 24, wind_m_s=0, wind_from_deg="")).window(self.end, 24)
        self.assertIsNone(w["summary"]["wind_from_deg"])
        self.assertEqual(w["vector_hours"], 24)
        self.assertEqual(w["status_by_field"]["wind_from_deg"], "undefined_resultant")

    def test_years_equal_weight_and_future_excluded(self):
        records = series(self.end, 24, air_temp_c=30)
        records += series(utc("2018-03-02T00:00:00Z"), 24, air_temp_c=10)
        records += series(utc("2019-03-04T00:00:00Z"), 48, air_temp_c=20)
        records += series(utc("2021-03-02T00:00:00Z"), 24, air_temp_c=100)
        w = historical_context(self.read(records), "2020-03-01")["windows"][0]
        ref = w["seasonal_reference"]["air_temp_c"]
        self.assertEqual(ref["reference_median"], 15)
        self.assertEqual(ref["difference"], 15)
        self.assertEqual(ref["comparison_years"], 2)
        self.assertEqual(ref["complete_days_by_year"], {"2018": 1, "2019": 2})

    def test_no_reference(self):
        w = historical_context(self.read(series(self.end, 24)), "2020-03-01")["windows"][0]
        self.assertIsNone(w["seasonal_reference"]["air_temp_c"]["difference"])
        self.assertEqual(w["seasonal_reference"]["air_temp_c"]["comparison_years"], 0)

    def test_assessment_identity_and_timing(self):
        a = self.read(series(self.end, 168))
        obj = {"request": {"reservoir_id": "kinneret", "lat": 32.82058,
                           "lon": 35.58735, "as_of": stamp(self.end), "horizon_hours": 24},
               "weather": {"forecast": []}, "water": {}, "risk": {"status": "unknown"}}
        old = json.dumps(obj, sort_keys=True)
        result = attach_to_assessment(a, obj, event_time="2020-03-01", seasonal=False)
        self.assertEqual(json.dumps(obj, sort_keys=True), old)
        self.assertEqual({k: result[k] for k in obj}, obj)
        with self.assertRaisesRegex(ValueError, "after assessment"):
            attach_to_assessment(a, obj, event_time="2020-03-02")
        obj["request"]["lat"] = 32.82
        with self.assertRaisesRegex(ValueError, "coordinates"):
            attach_to_assessment(a, obj, event_time="2020-03-01")

    def test_cli_offline_batch(self):
        self.read(series(self.end, 168))
        events = Path(self.tmp.name) / "events.json"
        events.write_text(json.dumps(["2020-03-01", "2020-02-29"]))
        before = self.path.read_bytes()
        run = subprocess.run([sys.executable, "-m", "modules.weather.history_analysis", str(self.path),
                              "--reservoir-id", "kinneret", "--site-id", "kinneret-tal-a",
                              "--events", str(events), "--no-seasonal"], capture_output=True, check=True)
        self.assertEqual(len(json.loads(run.stdout)), 2)
        self.assertEqual(before, self.path.read_bytes())

    @unittest.skipUnless(os.environ.get("ALGADOC_ILYA_ROOT"), "Separate Ilya checkout required")
    def test_real_risk_unchanged(self):
        import modules
        root = Path(os.environ["ALGADOC_ILYA_ROOT"]).resolve()
        modules.__path__.append(str(root / "modules"))
        self.addCleanup(modules.__path__.remove, str(root / "modules"))
        from modules.risk.engine import analyze
        team = json.loads((root / "examples/AlgaDoc-kinneret-team-v3.json").read_text(encoding="utf-8-sig"))
        expected = analyze(team["request"], team["weather"], team["water"])
        # Historical synthetic test at the actual risk fixture coordinates, not Tal A.
        event = team["water"]["observations"][0]["observed_at"]
        end = utc(event).replace(minute=0, second=0, microsecond=0)
        a = self.read(series(end, 168, lat=team["request"]["lat"], lon=team["request"]["lon"]))
        enriched = attach_to_assessment(a, team, event_time=event, seasonal=False)
        actual = analyze(enriched["request"], enriched["weather"], enriched["water"])
        self.assertEqual(actual, expected)
        self.assertEqual(set(actual[0]), {"mode", "status", "valid_until", "reasons", "limitation", "action_id"})
        self.assertEqual(enriched["historical_weather"]["kind"], "retrospective_reanalysis")
        self.assertEqual(enriched["historical_weather"]["windows"][0]["rows_present"], 24)
        self.assertEqual(actual[0]["status"], "routine")
        self.assertEqual(actual[1]["data_quality"]["weather_coverage"], 100.0)
        # Ilya's time contract rejects a forecast received after historical as_of.
        late_weather = dict(team["weather"], available_at="2026-12-28T00:00:00Z")
        _, late = analyze(team["request"], late_weather, team["water"])
        self.assertEqual(late["data_quality"]["weather_coverage"], 0.0)


if __name__ == "__main__":
    unittest.main()
