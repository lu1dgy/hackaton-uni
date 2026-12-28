"""AlgaDoc offline checks for monitoring with a private, disposable database."""
import json
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs
from urllib.request import Request, urlopen

from design.globe import monitor_worker, observations, serve_depth
from design.globe.storage import Store


SITE = dict(name="Lake Kinneret", lakeId=135, x=35.59, y=32.82, reservoir_id="kinneret")
KEY = "135@32.820000,35.590000"
SCENE = "2026-12-25T08:31:01.405000Z"
STAMP = "2026-12-27T16:30:00.123456Z"


class FakeProvider:
    def __init__(self):
        self.calls = []
        self.status = "watch"
        self.error = None
        self.received = STAMP
        self.scene = SCENE

    def __call__(self, kind, query):
        if kind == "water":
            sample = dict(metric="ndci", unit="1", value=0.12, observed_at=self.scene)
            return 200, dict(mode="live", available_at=self.received, observations=[sample] if self.scene else [])
        assert kind == "risk"
        self.calls.append(parse_qs(query))
        if self.error:
            if isinstance(self.error, Exception):
                raise self.error
            return self.error, dict(error="Unavailable")
        return 200, dict(mode="live", status=self.status, as_of=STAMP, input_times={"water": STAMP},
                         summary="NDCI changed.", reasons=["Review."], data_quality={"level": "high"})


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory(prefix="AlgaDoc-monitor-")))
        self.store = Store(self.folder)
        self.api = FakeProvider()
        self.worker = monitor_worker.MonitorWorker(self.store, self.api, interval_seconds=0.04)
        self.state = dict(following=[SITE], saved={}, updates=[], actions=[{"id": "one"}], demo=False)
        self.write()

    def write(self, **values):
        self.state.update(values)
        rev = self.store.workspace()[1]["revision"]
        self.assertEqual(self.store.workspace(dict(revision=rev, state=self.state))[0], 200)
        self.worker.changed()

    def check(self):
        self.worker._check(KEY, SITE)
        return self.worker.snapshot()

    def wait_for(self, predicate):
        end = time.monotonic() + 3
        while time.monotonic() < end:
            if predicate():
                return
            time.sleep(.01)
        self.fail("Worker did not reach expected state")

    def test_pre_upgrade_tab_does_not_remove_operator_log(self):
        current = self.store.workspace()[1]
        legacy = {k: v for k, v in current["state"].items() if k != "actions"}
        legacy["read"] = ["ack"]
        status, saved = self.store.workspace(dict(revision=current["revision"], state=legacy))
        self.assertEqual(status, 200)
        self.assertEqual(saved["state"]["actions"], [{"id": "one"}])
        self.assertEqual(saved["state"]["read"], ["ack"])

    def test_interval_and_restart_without_browser(self):
        before = self.store.workspace()
        self.worker.start()
        try:
            self.wait_for(lambda: len(self.api.calls) >= 3)
            result = self.worker.snapshot()
            self.assertTrue(result["enabled"])
            self.assertEqual(result["interval_seconds"], .04)
            self.assertEqual(len(result["checks"]), 1)
            self.assertEqual(len(result["updates"]), 1)
            update, = result["updates"]
            self.assertEqual(update, dict(id=f"{KEY}/risk/first/watch/{SCENE}", site=SITE, previous=None,
                                          asOf=STAMP, status="watch", quality={"level": "high"},
                                          reason="NDCI changed.", live=True))
            self.assertEqual(self.api.calls[0], dict(lat=["32.820000"], lon=["35.590000"],
                                                      reservoir_id=["kinneret"]))
        finally:
            self.worker.stop()
        self.assertEqual(before, self.store.workspace())
        self.worker = monitor_worker.MonitorWorker(Store(self.folder), self.api)
        self.assertEqual(len(self.check()["updates"]), 1)
        self.api.status = "priority"
        result = self.check()
        self.assertEqual([u["status"] for u in result["updates"]], ["priority", "watch"])
        self.assertEqual(result["updates"][0]["id"], f"{KEY}/risk/watch/priority/{SCENE}")
        self.assertEqual(before, self.store.workspace())

    def test_workspace_baseline_and_browser_deduplication(self):
        self.write(saved={KEY: {"lastStatus": "routine"}},
                   updates=[{"id": f"{KEY}/risk/routine/watch/{SCENE}"}])
        self.assertEqual(self.check()["updates"], [])
        self.api.status, self.api.scene = "unknown", None
        self.assertEqual(self.check()["updates"][0]["id"], f"{KEY}/risk/watch/unknown/empty")
        self.assertEqual(len(self.check()["updates"]), 1)

    def test_browser_transition_between_two_server_checks(self):
        self.api.status = "routine"
        self.assertFalse(self.check()["updates"])
        self.write(saved={KEY: {"lastStatus": "watch"}},
                   updates=[dict(id=f"{KEY}/risk/routine/watch/{SCENE}", live=True,
                                 status="watch", asOf=observations.timestamp())])
        self.api.status = "priority"
        self.assertEqual(self.check()["updates"][0]["id"], f"{KEY}/risk/watch/priority/{SCENE}")
        self.assertEqual(len(self.check()["updates"]), 1)

    def test_errors_do_not_create_transitions_or_erase_last_success(self):
        self.api.status = "routine"
        self.assertFalse(self.check()["updates"])
        for error in (429, 502, 504, RuntimeError("network")):
            self.api.error = error
            result = self.check()
            self.assertFalse(result["updates"])
            self.assertIsNone(result["checks"][0]["status"])
            self.assertTrue(result["checks"][0]["error"])
        self.api.status, self.api.error = "priority", None
        self.api.received = "2026-12-27T16:31:00Z"
        self.assertFalse(self.check()["updates"])
        self.api.received = STAMP
        result = self.check()
        self.assertEqual(result["updates"][0]["previous"], "routine")
        self.assertIsNone(result["checks"][0]["error"])

    def test_demo_unsubscribe_and_new_subscription(self):
        self.write(demo=True)
        self.worker.start()
        self.addCleanup(self.worker.stop)
        self.assertFalse(self.worker.snapshot()["enabled"])
        self.write(demo=False, following=[dict(SITE, reservoir_id="demo-01"), {}, None,
                                          dict(SITE, y=91), dict(SITE, mode="simulation")])
        time.sleep(.1)
        self.assertFalse(self.api.calls)
        self.write(following=[SITE, SITE])
        self.wait_for(lambda: self.worker.snapshot()["updates"])
        self.write(following=[])
        self.wait_for(lambda: KEY not in self.worker._next)
        count = len(self.api.calls)
        time.sleep(.1)
        self.assertEqual(count, len(self.api.calls))
        self.assertFalse(self.worker.snapshot()["checks"])
        self.assertFalse(self.worker.snapshot()["updates"])
        self.api.status = "routine"
        self.write(following=[SITE])
        self.wait_for(lambda: self.worker.snapshot()["checks"])
        self.assertEqual(self.worker.snapshot()["updates"], [])

    def test_unsubscribe_while_request_is_running(self):
        def lookup(kind, query):
            if kind == "risk":
                self.write(following=[])
            return self.api(kind, query)
        self.worker.lookup = lookup
        self.check()
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM monitor_checks").fetchone()[0], 0)

    def test_retention_multiple_points_and_rounding(self):
        other = dict(SITE, y=0.0078125, x=-0.0)
        key = "135@0.007813,0.000000"
        self.assertIn(key, monitor_worker.subscriptions({"following": [other]}))
        self.write(following=[SITE, other])
        self.worker._check(key, other)
        for i in range(55):
            self.api.scene = f"2026-12-25T08:31:{i:02d}Z"
            self.api.status = ("watch", "routine")[i % 2]
            self.worker._check(KEY, SITE)
        result = self.worker.snapshot()
        self.assertEqual([r["key"] for r in result["checks"]], [KEY, key])
        self.assertEqual(sum(r["key"] == KEY for r in result["history"]), 24)
        self.assertEqual(result["history"][0], result["checks"][0])
        self.assertEqual(result["history"][-1], result["checks"][1])
        self.assertEqual(len(result["updates"]), 50)
        self.assertTrue(result["updates"][0]["id"].endswith(self.api.scene))
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM monitor_checks").fetchone()[0], 25)

    def test_http_workspace_wakes_worker_and_serves_latest(self):
        self.write(following=[])
        self.worker = monitor_worker.MonitorWorker(self.store, self.api)
        self.enterContext(patch.multiple(serve_depth, DB=self.store, MONITOR=self.worker))
        self.enterContext(patch.object(serve_depth.Handler, "log_message"))
        server = self.enterContext(serve_depth.AtlasServer(("127.0.0.1", 0), serve_depth.Handler))
        thread = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 1)
        self.addCleanup(server.shutdown)
        self.worker.start()
        self.addCleanup(self.worker.stop)
        root = f"http://127.0.0.1:{server.server_port}"
        with urlopen(root + "/monitoring", timeout=3) as response:
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(json.load(response), dict(enabled=True, interval_seconds=300, checks=[],
                                                       history=[], updates=[]))
        self.state.update(following=[SITE])
        body = dict(revision=self.store.workspace()[1]["revision"], state=self.state)
        req = Request(root + "/workspace", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=3) as response:
            saved = json.load(response)
        self.wait_for(lambda: self.worker.snapshot()["updates"])
        with urlopen(root + "/monitoring", timeout=3) as response:
            payload = json.load(response)
        self.assertEqual(payload["checks"][0]["key"], KEY)
        self.assertEqual(payload["updates"][0]["asOf"], STAMP)
        self.assertEqual(self.store.workspace()[1], saved)

    def test_real_lookup_reuses_cached_water(self):
        with patch.multiple(observations, STORE=self.store, CACHE=observations.OrderedDict(), PENDING={}):
            def inputs(kind, req):
                if kind == "weather":
                    return 502, dict(source_unavailable=True)
                return 200, dict(mode="live", source="test", limitation="", available_at=STAMP,
                                  lat=req["lat"], lon=req["lon"], reservoir_id=req["reservoir_id"],
                                  observations=[dict(observed_at=SCENE, metric="ndci", unit="1", value=.12)])
            def risk(kind, payload):
                return dict(mode="live", status="watch", valid_until="2099-12-31T23:00:00Z",
                            reasons=["Review."], limitation="", action_id="review")
            self.worker.lookup = observations.lookup
            with patch.object(observations, "fetch", side_effect=inputs) as fetch, \
                    patch.object(observations, "invoke", side_effect=risk):
                result = self.check()
            self.assertEqual([c.args[0] for c in fetch.call_args_list].count("water"), 1)
            self.assertIsNone(result["checks"][0]["error"])
            self.assertEqual(result["updates"][0]["id"], f"{KEY}/risk/first/watch/{SCENE}")

    def test_real_lookup_provider_outage_does_not_create_alert(self):
        self.worker.lookup = observations.lookup
        with patch.multiple(observations, STORE=self.store, CACHE=observations.OrderedDict(), PENDING={}), \
                patch.object(observations, "invoke", side_effect=OSError("Offline")):
            result = self.check()
        self.assertEqual(result["checks"][0]["error"], "HTTP 502: Missing water input for assessment.")
        self.assertIsNone(result["checks"][0]["status"])
        self.assertEqual(result["updates"], [])


if __name__ == "__main__":
    unittest.main()
