"""AlgaDoc · offline IOLR, ERA5 and Sentinel-2 coverage checks."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from modules.water import match_history as match
from modules.weather.history import core as weather


CUTOFF = weather.parse("2018-01-04T00:00:00Z")
SPAN = [{"start": "2017-12-28", "end": "2018-01-03"}]
COVERED = match.dates(SPAN)


def scene(identifier, hours, *, lag=0):
    acquired = CUTOFF - hours * weather.HOUR
    return {
        **weather.SITE, "observed_at": weather.stamp(acquired),
        "available_at": weather.stamp(acquired + lag * weather.HOUR),
        "scene_id": identifier, "ndci": "0", "valid_pixels": "25", "total_pixels": "25",
        "area_m2": "10000", "source": "https://example.org/" + identifier, "algorithm": "ndci-v1",
        "status": "usable", "reason": "", "scl_classes": "",
    }


def by_day(*rows):
    result = {}
    for row in rows:
        result.setdefault(weather.parse(row["observed_at"]).date(), []).append(row)
    return result


class WeeklyTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def archive(self, log, daily):
        manifest = {"site": weather.SITE, "coverage": SPAN, "errors": []}
        (self.root / "AlgaDoc-manifest.json").write_text(json.dumps(manifest))
        weather.write_csv(self.root / "AlgaDoc-scenes.csv", log, list(scene("sample", 1)))
        fields = (*weather.SITE, *match.SCENE_KEYS)
        weather.write_csv(self.root / "AlgaDoc-water.csv",
                          [{k: row[k] for k in fields} for row in daily], fields)

    def test_half_open_week(self):
        records = by_day(scene("old", 168.0001), scene("edge", 168),
                         scene("midnight", 0), scene("later", -1))
        row = match.satellite_window(CUTOFF, records, COVERED, set())
        self.assertEqual((row["scene_id"], row["age_hours"], row["candidates"]), ("edge", 168, 1))

    def test_retro_and_as_of_can_differ_on_the_same_day(self):
        early, later = scene("first", 5, lag=1), scene("last", 2, lag=48)
        self.archive([later, early], [later])
        by_date, coverage, errors, _ = match.read_satellite(self.root)
        row = match.satellite_window(CUTOFF, by_date, coverage, errors)
        self.assertEqual((row["scene_id"], row["as_of_scene_id"]), ("last", "first"))
        self.assertEqual(row["as_of_age_hours"], 5)
        self.assertEqual(row["available_at"], later["available_at"])

    def test_gap_reasons(self):
        examples = [
            ({}, COVERED, set(), "no_scene"),
            ({}, set(), set(), "outside_archive"),
            ({}, {min(COVERED)}, set(), "partial_window"),
            ({}, set(), {max(COVERED)}, "catalogue_error"),
            (by_day(dict(scene("a", 5), status="read_error")), COVERED, set(), "read_error"),
            (by_day(dict(scene("a", 5), status="filtered", reason="scl_non_water", scl_classes="8 9")),
             COVERED, set(), "filtered"),
        ]
        for records, days, errors, expected in examples:
            with self.subTest(expected):
                row = match.satellite_window(CUTOFF, records, days, errors)
                self.assertEqual(row["gap_reason"], expected)
                self.assertIsNone(row["age_hours"])
                self.assertIsNone(row["ndci"])
                if expected == "filtered":
                    self.assertEqual(row["scl_classes"], "8 9")

    def test_latest_read_failure_retains_value_and_marks_uncertainty(self):
        observation = scene("usable", 4)
        earlier = dict(scene("earlier", 6), status="read_error")
        later = dict(scene("later", 2), status="read_error")
        records = by_day(earlier, observation, later)
        row = match.satellite_window(CUTOFF, records, COVERED, set())
        self.assertEqual(row["latest_status"], "later_read_error")
        self.assertEqual((row["read_errors"], row["read_error_days"]), (2, 1))
        self.assertEqual((row["scene_id"], row["gap_reason"]), ("usable", ""))
        older_only = match.satellite_window(CUTOFF, by_day(earlier, observation), COVERED, set())
        self.assertEqual(older_only["latest_status"], "complete")
        self.assertEqual(older_only["read_error_days"], 1)

    def test_catalogue_error_with_and_without_a_saved_observation(self):
        errors = {max(COVERED)}
        row = match.satellite_window(CUTOFF, {}, COVERED, errors)
        self.assertEqual((row["checked_days"], row["gap_reason"]), (6, "catalogue_error"))
        saved = match.satellite_window(CUTOFF, by_day(scene("prior-day", 25)), COVERED, errors)
        self.assertEqual(saved["latest_status"], "catalogue_error")
        self.assertEqual(saved["scene_id"], "prior-day")
        self.assertEqual(saved["gap_reason"], "")

    def test_guard_station_and_daily_observation(self):
        sample = scene("station", 4)
        self.archive([dict(sample, lat=32.82, lon=35.59)], [sample])
        with self.assertRaisesRegex(ValueError, "Station A"):
            match.read_satellite(self.root)
        self.archive([sample], [dict(sample, ndci="0.1")])
        with self.assertRaisesRegex(ValueError, "disagree"):
            match.read_satellite(self.root)
        self.archive([sample, sample], [sample])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            match.read_satellite(self.root)

    def test_missing_weather_preserves_iolr(self):
        e = {"event": "2018-01-04", "cutoff": CUTOFF, "event_source": "IOLR", "biomass_normalized": 0.0}
        row, = match.match_weeks([e], {}, by_day(scene("ok", 4)), COVERED, set())
        self.assertEqual(row["quality"], "missing")
        self.assertEqual(row["matched"], 0)
        self.assertEqual(row["biomass_normalized"], 0)

    def test_scene_weather_excludes_the_current_hour_and_preserves_gaps(self):
        file = self.root / "AlgaDoc-weather.csv"
        rows = [
            {**weather.SITE, "time_utc": weather.stamp(CUTOFF - n * weather.HOUR), "air_temp_c": 25,
             "wind_m_s": 1, "wind_from_deg": 5, "precip_mm": 100 if n == 1 else 1,
             "shortwave_w_m2": 10, "cell_lat": 32.75, "cell_lon": 35.5, "model": "era5",
             "retrieved_at": "2026-12-27T10:00:00Z"}
            for n in range(169, 0, -1)
        ]
        weather.write_csv(file, rows, weather.COLUMNS)
        samples = [scene("morning", 0.5)]
        result = list(match.scene_weather(samples, file))
        self.assertEqual([r["sum_precip_mm"] for r in result], [24, 72, 168])
        self.assertEqual(result[0]["cutoff_utc"], "2018-01-03T23:00:00Z")
        weather.write_csv(file, rows[1:], weather.COLUMNS)
        partial = list(match.scene_weather(samples, file))[-1]
        self.assertEqual(partial["weather_gap"], "missing_hours")
        self.assertEqual(partial["precip_mm_filled_hours"], 167)
        self.assertIsNone(partial["sum_precip_mm"])

    def test_actual_weather_and_iolr_reproducible(self):
        sample = scene("timely-acquisition", 12, lag=144)
        self.archive([sample], [sample])
        result = match.build(self.root)
        self.assertEqual(result["scenes_sha256"],
                         hashlib.sha256((self.root / "AlgaDoc-scenes.csv").read_bytes()).hexdigest())
        self.assertEqual(result["all"]["iolr_dates"], 1096)
        self.assertEqual(result["all"]["biomass_dates"], 659)
        pilot = result["pilot"]
        self.assertEqual((pilot["iolr_dates"], pilot["biomass_dates"], pilot["zero_biomass_dates"]),
                         (157, 77, 14))
        self.assertEqual(pilot["matched_dates"], 1)
        self.assertEqual(pilot["satellite_as_of_dates"], 0)
        self.assertEqual(pilot["weather_as_of_dates"], 0)
        self.assertEqual(pilot["matched_as_of_dates"], 0)
        table = list(match.read_rows(self.root / "AlgaDoc-weekly-2018-2020.csv"))
        self.assertEqual(table[0]["biomass_normalized"], "0.0")
        self.assertEqual(table[0]["matched"], "1")
        self.assertEqual(table[0]["as_of_scene_id"], "")
        self.assertEqual(sum(r["biomass_normalized"] == "" for r in table), 80)
        files = {path: path.read_bytes() for path in self.root.glob("AlgaDoc-weekly*")}
        match.build(self.root)
        self.assertEqual(files, {path: path.read_bytes() for path in files})
        self.archive([], [])
        self.assertEqual(match.build(self.root)["weather_at_scenes"]["satellite_dates"], 0)
        self.assertEqual(list(match.read_rows(self.root / "AlgaDoc-weekly-weather-at-scenes.csv")), [])


if __name__ == "__main__":
    unittest.main()
