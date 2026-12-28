"""Offline tests for the AlgaDoc satellite history HTTP endpoint."""
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest.mock import patch
from urllib.parse import urlencode

from design.globe import serve_depth as server

sat = server.SATELLITE
ENDPOINT = "/observations/satellite"
POINT = dict(lat=32.82058, lon=35.58735)
NEARBY = dict(lat=32.82, lon=35.59)
BODY = dict(POINT, start="2018-01-01", end="2020-12-31")
SITE = dict(POINT, site_id="kinneret-tal-a", reservoir_id="kinneret")
ORIGINAL = dict(site=SITE, rows=[dict(available_at="2026-12-27T10:00:00Z")])


class Worker:
    """Controllable substitute for only the external catalogue/raster process."""
    def __init__(self, args, **kwargs):
        self.args = args
        self.finished = Event()
        self.code = 0

    def wait(self):
        if not self.finished.wait(10):
            raise TimeoutError
        return self.code

    def terminate(self):
        self.code = -15
        self.finished.set()

    kill = terminate


class SatelliteTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory(prefix="AlgaDoc-satellite-")))
        self.cache = base / "cache"
        self.source = base / "source"
        self.source.mkdir()
        self.file = self.source / "AlgaDoc-manifest.json"
        self.file.write_text(json.dumps(ORIGINAL))
        (self.source / "subfolder").mkdir()
        (self.source / "skip.json").write_text("{}")
        self.enterContext(patch.multiple(
            sat, enabled=True,
            locate=lambda lat, lon: self.source if (lat, lon) == (POINT["lat"], POINT["lon"]) else None,
            archive=lambda folder: json.loads((folder / self.file.name).read_bytes())))
        self.worker = self.enterContext(patch.object(sat.subprocess, "Popen", side_effect=Worker))
        self.enterContext(patch.object(server, "DATA_DIR", self.cache))
        self.enterContext(patch.object(server.Handler, "log_message"))
        self.http = self.enterContext(server.AtlasServer(("127.0.0.1", 0), server.Handler))
        self.service = self.http.satellite
        Thread(target=self.http.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.http.shutdown)

    def request(self, method, path, body=None, **headers):
        connection = HTTPConnection(*self.http.server_address, timeout=2)
        try:
            if body is not None:
                headers.setdefault("Content-Type", "application/json")
                body = json.dumps(body)
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def read(self, **point):
        return self.request("GET", ENDPOINT + "?" + urlencode(point or POINT))

    def start(self, body=BODY, **headers):
        return self.request("POST", ENDPOINT, body, **headers)

    def finish(self, code=0, data=None, point=POINT):
        job = self.service.jobs[(point["lat"], point["lon"])]
        process = job["process"]
        if data is not None:
            (Path(process.args[-1]) / self.file.name).write_text(json.dumps(data))
        process.code = code
        process.finished.set()
        job["thread"].join(timeout=2)
        self.assertFalse(job["thread"].is_alive())

    def test_read_only_exact_coordinates(self):
        self.assertTrue(self.request("GET", "/observations/status")[1]["satellite_history"])
        self.assertEqual(self.read(), (200, dict(status="ready", archive=ORIGINAL)))
        for other in [NEARBY, dict(POINT, lat=32.8205801), dict(lat=-90, lon=180)]:
            self.assertEqual(self.read(**other), (200, dict(status="idle", archive=None)))
        self.assertFalse(self.cache.exists())
        self.worker.assert_not_called()

    def test_request_validation(self):
        for query in ("", "lat=0", "lat=1&lon=-181", "lat=0&lon=0&lon=0", "lat=NaN&lon=1"):
            self.assertEqual(self.request("GET", ENDPOINT + "?" + query)[0], 400)
        for change in [dict(lat=None), dict(lon=True), dict(lat=91), dict(lon="1"), dict(start="2014-12-31"),
                       dict(start="2019-02-29"), dict(end="9999-01-01"), dict(end="2017-12-31"),
                       dict(start="20180101"), dict(site_id="../not-allowed")]:
            self.assertEqual(self.start(dict(BODY, **change))[0], 400)
        self.assertEqual(self.start(**{"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.start(Origin="https://other.invalid")[0], 403)
        self.assertEqual(self.start({"lat": "0" * 1024})[0], 413)
        self.worker.assert_not_called()

    def test_concurrent_duplicate_progress_and_live_isolation(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(self.start, [BODY] * 4))
        self.assertTrue(all(code == 202 and item["status"] == "running" for code, item in results))
        self.worker.assert_called_once()
        args = self.worker.call_args.args[0]
        folder = Path(args[-1])
        self.assertTrue(folder.is_relative_to(self.cache))
        self.assertEqual([p.name for p in folder.iterdir()], [self.file.name])
        self.assertIn(SITE["site_id"], args)
        progress = Path(args[args.index("--progress") + 1])
        progress.write_text('{"done":2,"total":8}')
        state = self.read()[1]
        self.assertEqual((state["done"], state["total"], state["archive"]), (2, 8, ORIGINAL))
        self.assertEqual(self.start(dict(BODY, end="2019-01-01"))[0], 409)
        self.assertEqual(self.start(dict(BODY, **NEARBY))[0], 202)
        self.assertEqual(self.start(dict(BODY, lat=3))[0], 429)
        self.assertEqual(self.request("GET", "/observations/status")[0], 200)
        self.assertIsNone(self.read(**NEARBY)[1]["archive"])
        self.finish(point=NEARBY, code=2)
        self.finish()
        self.assertEqual(self.read()[1]["status"], "ready")
        self.assertEqual(self.read(**NEARBY)[1]["status"], "error")

    def test_partial_retry_restart_and_wrong_point(self):
        more = dict(ORIGINAL, rows=ORIGINAL["rows"] + [dict(available_at="2026-12-27T11:00:00Z")])
        self.start()
        self.finish(1, more)
        partial = self.read()[1]
        self.assertEqual((partial["archive"], partial["status"]), (more, "error"))
        self.assertEqual(self.start()[1]["archive"], more)
        self.finish()
        self.assertEqual(self.read()[1]["status"], "ready")
        self.assertEqual(json.loads(self.file.read_bytes()), ORIGINAL)
        restart = sat.History(self.cache)
        self.assertEqual(restart.lookup(urlencode(POINT))[1]["archive"], more)
        self.start()
        self.finish(0, dict(more, site=dict(SITE, **NEARBY)))
        self.assertEqual(self.read()[1]["status"], "error")
        self.assertEqual(self.read()[1]["archive"], more)

    def test_uncatalogued_point_gets_stable_id_and_own_archive(self):
        point = dict(lat=-0.000001, lon=34.5)
        body = dict(BODY, **point)
        self.assertEqual(self.start(body)[0], 202)
        args = self.worker.call_args.args[0]
        self.assertIn("--lat=-1e-06", args)
        site_id = args[args.index("--site-id") + 1]
        reservoir_id = args[args.index("--reservoir-id") + 1]
        self.assertNotEqual(site_id, SITE["site_id"])
        data = dict(site=dict(point, site_id=site_id, reservoir_id=reservoir_id), rows=[])
        self.finish(data=data, point=point)
        self.assertEqual(self.read(**point)[1]["archive"], data)
        self.assertEqual(self.read()[1]["archive"], ORIGINAL)
        self.start(body)
        self.assertIn(site_id, self.worker.call_args.args[0])
        self.finish(point=point, code=2)
        self.assertEqual(self.read(**point)[1]["archive"], data)

    def test_incomplete_seed_and_invalid_site_are_not_successes(self):
        self.file.write_text(json.dumps(dict(ORIGINAL, months=[{"read_error": 1}])))
        self.assertEqual(self.read()[1]["status"], "error")
        self.file.write_text(json.dumps(dict(ORIGINAL, site=dict(SITE, **NEARBY))))
        self.assertEqual(self.read()[0], 503)
        self.assertEqual(self.start()[0], 503)
        self.worker.assert_not_called()

    def test_shutdown_keeps_last_snapshot(self):
        self.start()
        self.service.stop()
        state = sat.History(self.cache).lookup(urlencode(POINT))[1]
        self.assertEqual((state["status"], state["archive"]), ("error", ORIGINAL))
        self.assertEqual(self.start()[0], 503)


if __name__ == "__main__":
    unittest.main()
