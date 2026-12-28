"""AlgaDoc · deterministic catalogue, raster, incremental and offline regressions."""
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import UTC, date, datetime, timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import requests

from modules.water import backfill as b, history_export as h, stac_history as stac, water
from modules.water.import_control import CONTROL, original_rows

SITE = dict(reservoir_id="test", site_id="station-1", lat=1.234, lon=-179.999)
START = datetime(2020, 2, 29, tzinfo=UTC)
END = START + timedelta(days=1)
FIRST = START.date()
OBS = {"value": .03, "valid_pixels": 23, "area_m2": 10000}


def scene(sid="a", hour=1, orbit=1, collection=water.COLLECTION):
    return dict(id=sid, collection=collection,
                properties={"datetime": stac.stamp(START + timedelta(hours=hour)),
                            "s2:datatake_id": "GS2A_start_%06d_N04.00" % orbit,
                            "s2:processing_baseline": "04.00", "grid:code": "MGRS-01SAB"})


def pc_page(ids, more=False, **kwargs):
    links = [{"rel": "next", "href": stac.PC + "/search?token=more"}] if more else []
    return dict(features=[scene(sid, collection=stac.PC_COLLECTION) for sid in ids],
                numberReturned=len(ids), links=links, **kwargs)


class Catalogues(unittest.TestCase):
    def test_split_at_midnight_and_limit(self):
        a, mid, end = scene(), scene("b", 12), scene("c", 24)
        pages = [dict(numberMatched=3, features=[a]), dict(numberMatched=2, features=[a, mid]),
                 dict(numberMatched=2, features=[mid, end])]
        with patch.object(stac, "_request", side_effect=pages):
            self.assertEqual(stac.catalogue(SITE, START, END), [a, mid])
        pages[0]["numberMatched"] = 4
        with patch.object(stac, "_request", side_effect=pages), self.assertRaises(ValueError):
            stac.catalogue(SITE, START, END)

    def test_invalid_earth_pages(self):
        for page in [dict(numberMatched=1, features=[]), dict(numberMatched=2, features=[scene()]*2),
                     dict(numberMatched=1, features=[scene(hour=-1)]), dict(numberMatched=False, features=[]),
                     dict(numberMatched=1, features=[scene(collection="other")])]:
            with self.subTest(page=page), patch.object(stac, "_request", return_value=page), self.assertRaises(ValueError):
                stac.catalogue(SITE, START, END)

    def test_next_cursor_and_early_count(self):
        for count in (2, 3):
            pages = [pc_page("a", True, numberMatched=count), pc_page("b")]
            with patch.object(stac, "_request", side_effect=pages):
                if count == 2:
                    self.assertEqual([s["id"] for s in stac.planetary(SITE, START, END)], ["a", "b"])
                else:
                    with self.assertRaises(ValueError):
                        stac.planetary(SITE, START, END)
        for end in (pc_page("b", True), pc_page("a"), pc_page("b", numberMatched=1)):
            with patch.object(stac, "_request", side_effect=[pc_page("a", True, numberMatched=2), end]), self.assertRaises(ValueError):
                stac.planetary(SITE, START, END)

    def test_pc_corrects_baseline_when_metadata_is_absent(self):
        s = scene(collection=stac.PC_COLLECTION)
        s["_provider"] = "planetary"
        s["assets"] = {k: {"href": "sample"} for k in ("SCL", "B04", "B05")}
        with patch.object(stac, "_signed", return_value="not-exported"):
            for pb, offset in (("03.00", 0), ("04.00", -.1), ("05.00", -.1)):
                s["properties"]["s2:processing_baseline"] = pb
                band = stac.for_sampling(s)["assets"]["red"]["raster:bands"][0]
                self.assertEqual((band["scale"], band["offset"], band["nodata"]), (.0001, offset, 0))
            s["assets"]["B04"]["raster:bands"] = [{"offset": 0}]
            self.assertEqual(stac.for_sampling(s)["assets"]["red"]["raster:bands"][0]["offset"], 0)
            with patch.object(water, "sample", return_value=OBS):
                result = b.measure(SITE, s)
                self.assertTrue(result["source"].startswith(stac.PC))
                self.assertNotIn("not-exported", str(result))

    def test_earlier_provider_priority_and_distinct_tiles(self):
        sample = scene()
        same = scene()
        same["properties"]["s2:mgrs_tile"] = "1SAB"
        self.assertEqual(stac.acquisition(sample), stac.acquisition(same))
        items = {k: dict(scene_id=k, acquisition=key, provider=src)
                 for k, src, key in [("a", "earth", "X"), ("b", "planetary", "X"),
                                     ("c", "c1", "X"), ("d", "planetary", "Y")]}
        self.assertEqual(b.resolve(items), {"c", "d"})
        self.assertEqual(items["a"]["selected_scene_id"], "c")

    def test_split_granule_only_replaces_nodata_not_clouds_or_land(self):
        a, b_id, mirror = "split_1", "split_2", "mirror"
        items = {k: dict(scene_id=k, provider=p, product_uri=product, acquisition="orbit-tile")
                 for k, p, product in [(a,"planetary","first"),(b_id,"planetary","second"),
                                       (mirror,"earth","second")]}
        for rejection in (dict(reason="masked_pixels"), dict(reason="scl_non_water", scl_classes="0")):
            self.assertEqual(b.resolve(items, {b_id:rejection}), {a})
            self.assertEqual(b.resolve(items, {b_id:rejection, a:rejection}), {b_id})
        for code in ("9", "4", "5 8"):
            self.assertEqual(b.resolve(items, {b_id:dict(reason="scl_non_water", scl_classes=code)}), {b_id})


class Backfill(unittest.TestCase):
    def setUp(self):
        self.enterContext(redirect_stdout(StringIO()))
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(stac.requests, "get", side_effect=AssertionError("network")))
        self.search = self.enterContext(patch.object(b, "search", return_value=[scene()]))
        self.sample = self.enterContext(patch.object(water, "sample", return_value=OBS))

    def load(self, first=FIRST, last=FIRST, **kwargs):
        return b.extract(SITE, first, last, self.out, workers=1, c1_only=True, **kwargs)

    def test_resume_daily_pick_gap_month_and_partial_ranges(self):
        self.search.return_value = [scene(), scene("b", 11, 2), scene("c", 17, 3)]
        def quality(s, lon, lat, diagnostics):
            if s["id"] == "c":
                diagnostics.update(reason="scl_non_water", scl_classes="5 8")
                return None
            return OBS
        self.sample.side_effect = quality
        self.assertTrue(self.load())
        first = h.archive(self.out)
        self.assertEqual([r["scene_id"] for r in first["days"]], ["b"])
        self.assertEqual(first["months"][0]["land"], 1)
        self.assertTrue(self.load())
        self.assertEqual(self.sample.call_count, 3)
        self.search.return_value = []
        self.assertTrue(self.load(date(2020,4,1), date(2020,4,3)))
        again = h.archive(self.out)
        self.assertEqual(first["days"], again["days"])
        self.assertEqual([m["checked_days"] for m in again["months"]], [1,0,3])
        self.assertEqual(len(again["coverage"]), 2)
        self.assertFalse((self.out/"water_cache.sqlite3").exists())

    def test_failed_recheck_retains_measurements_without_certifying_coverage(self):
        self.assertTrue(self.load())
        before = h.archive(self.out)
        self.search.side_effect = requests.Timeout()
        self.assertFalse(self.load())
        failed = h.archive(self.out)
        self.assertEqual(failed["days"], before["days"])
        self.assertEqual(failed["coverage"], [])
        self.assertEqual(failed["months"][0]["checked_days"], 0)
        self.assertIn("Timeout", failed["errors"][0]["reason"])
        self.search.side_effect = None
        self.assertTrue(self.load())
        self.assertEqual(h.archive(self.out)["errors"], [])
        self.assertEqual(h.archive(self.out)["coverage"], before["coverage"])
        self.sample.assert_called_once()

    def test_split_granule_recovery_is_cached(self):
        self.search.return_value = [scene("part1"), scene("part2")]
        def split(s, lon, lat, diagnostics):
            if s["id"] == "part2":
                diagnostics["reason"] = "masked_pixels"
                return None
            return OBS
        self.sample.side_effect = split
        self.assertTrue(self.load())
        saved = h.archive(self.out)
        self.assertEqual(saved["days"][0]["scene_id"], "part1")
        self.assertEqual(saved["months"][0]["candidates"], 1)
        self.assertEqual(h.read_csv(self.out/"AlgaDoc-superseded.csv")[0]["scene_id"], "part2")
        self.assertTrue(self.load())
        self.assertEqual(self.sample.call_count, 2)
        self.assertEqual(h.archive(self.out)["days"], saved["days"])

    def test_empty_day_vs_failed_provider(self):
        self.search.return_value = []
        self.assertTrue(self.load())
        self.assertEqual(h.archive(self.out)["months"][0]["checked_days"], 1)
        self.search.side_effect = requests.ConnectionError()
        self.assertFalse(self.load(date(2019,12,31), date(2020,1,1)))
        self.assertEqual(h.archive(self.out)["months"][0]["checked_days"], 0)
        self.assertEqual(h.archive(self.out)["errors"][0]["end"], "2020-01-01")

    def test_retry_only_unread_scenes_and_never_drop_old_ids(self):
        self.search.return_value = [scene(), scene("b", 14, 2)]
        self.sample.side_effect = [OBS, OSError("private"), OBS]
        self.assertFalse(self.load())
        old = h.read_csv(self.out/"AlgaDoc-scenes.csv")
        self.assertEqual((old[1]["status"], old[1]["reason"]), ("read_error", "OSError"))
        self.assertTrue(self.load())
        new = h.read_csv(self.out/"AlgaDoc-scenes.csv")
        self.assertEqual(old[0], new[0])
        self.assertEqual(self.sample.call_count, 3)
        self.search.return_value = [scene()]
        self.assertFalse(self.load())
        self.assertEqual(new, h.read_csv(self.out/"AlgaDoc-scenes.csv"))

    def test_journal_and_wrong_point(self):
        row = b.measure(SITE, scene())
        (self.out/".AlgaDoc-pending.jsonl").write_text(json.dumps(row)+'\n{"torn":')
        self.assertTrue(self.load())
        self.assertEqual(h.archive(self.out)["days"][0]["available_at"], row["available_at"])
        self.sample.assert_called_once()
        with self.assertRaises(ValueError):
            b.extract(dict(SITE, lat=1.234001), FIRST, FIRST, self.out)
        with b.exclusive(self.out), self.assertRaises(BlockingIOError):
            self.load()

    def test_day_rollover_rechecks_previous_edge(self):
        self.search.return_value = []
        edge = datetime(2020,2,29,12,tzinfo=UTC)
        old = {"checked_at": b.stamp(edge), "provider_coverage": {"c1":[dict(start=str(FIRST),end=str(FIRST))]}}
        _, checked, _ = b.collect(SITE, FIRST+b.DAY, FIRST+b.DAY, edge+b.DAY, ["c1"], old, {})
        self.assertEqual(self.search.call_args.args[2], START)
        self.assertEqual(checked["c1"], {"2020-02-29","2020-03-01"})

    def test_future_rejected(self):
        with self.assertRaises(ValueError):
            self.load(FIRST, datetime.now(UTC).date()+b.DAY)
        self.search.assert_not_called()


class SavedArchives(unittest.TestCase):
    def test_open_water_backfill_preserves_first_receipts_and_area_matches(self):
        with tempfile.TemporaryDirectory() as work, redirect_stdout(StringIO()), patch.object(b, "search", return_value=[]):
            for name in ("malawi-open", "titicaca-open", "garda-open"):
                folder = Path(work) / name
                shutil.copytree(h.ROOT / name, folder)
                before = h.archive(folder)
                missing = date.fromisoformat(before["start"]) - timedelta(days=1)
                self.assertTrue(b.extract(before["site"], missing, missing, folder, workers=1))
                after = h.archive(folder)
                self.assertEqual(after["start"], str(missing))
                for key in ("days", "site", "lake_context", "survey_csv"):
                    self.assertEqual(after[key], before[key])

    def test_control_keeps_original_timestamps_and_separate_locations(self):
        original = {r["scene_id"]: r["available_at"] for r in original_rows(CONTROL) if r["status"] == "usable"}
        control = h.archive(CONTROL)
        self.assertEqual(len(original), 108)
        for row in control["days"]:
            if row["scene_id"] in original:
                self.assertEqual(row["available_at"], original[row["scene_id"]])
        self.assertNotIn("weekly", control)
        self.assertEqual(h.locate(32.82, 35.59), CONTROL)
        self.assertIsNone(h.locate(32.820581,35.58735))

    def test_packaged_snapshot_matches_portable_csv(self):
        package = json.loads(h.ATLAS.read_bytes())
        for data in package["archives"]:
            site = data["site"]
            self.assertEqual(data, h.archive(h.locate(site["lat"], site["lon"])))
            for m in data["months"]:
                self.assertEqual(m["candidates"], m["usable"] + m["filtered"] + m["read_error"])
                self.assertEqual(m["filtered"], m["land"] + m["cloud"] + m["other"] + m["insufficient_pixels"])
        station = next(a for a in package["archives"] if a["site"]["site_id"]=="kinneret-tal-a")
        self.assertEqual(station["weekly"]["pilot"]["zero_biomass_dates"], 14)
        self.assertEqual(station["weekly"]["pilot"]["matched_as_of_dates"], 0)
