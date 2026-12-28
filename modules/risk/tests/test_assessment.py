import json
import unittest
from http.server import ThreadingHTTPServer
from threading import Thread
from urllib.request import Request, urlopen

from modules.risk import assessment, calculate_risk
from modules.risk.dashboard import Handler, HERE, catalog


def example(name):
    path = HERE / "examples" / f"AlgaDoc-{name}.json"
    row = json.loads(path.read_text(encoding="utf-8"))
    return {key: row[key] for key in ("request", "weather", "water")}


class AssessmentTests(unittest.TestCase):
    def test_v3_saved_assessments(self):
        path = HERE / "examples" / "assessment-v3.json"
        expected = json.loads(path.read_text(encoding="utf-8"))
        rows = [item for item in catalog(include_examples=True) if item["group"] == "team"]
        self.assertEqual(len(rows), 4)
        self.assertEqual([assessment(**row["inputs"], archive=True) for row in rows], expected)
        self.assertEqual([{k: row[k] for k in ("request", "risk", "data_quality")}
                          for row in rows], expected)

    def test_contract(self):
        for item in catalog():
            payload = assessment(**item["inputs"], archive=True)
            self.assertEqual(set(payload), {"request", "risk", "data_quality"})
            self.assertEqual(set(payload["risk"]), {
                "status", "mode", "valid_until", "action_id", "limitation", "reasons"})
            self.assertEqual(payload["risk"], calculate_risk(**item["inputs"], archive=True))
            self.assertEqual(payload["data_quality"], item["diagnostics"]["data_quality"])
            json.dumps(payload, allow_nan=False)

    def test_http_switch(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                responses = []
                for name, level in (("biwa", "medium"), ("kinneret", "high"), ("biwa", "medium")):
                    inputs = example(name + "-team-v3")
                    data = json.dumps({"inputs": inputs}).encode()
                    url = f"http://127.0.0.1:{server.server_port}/evaluate"
                    req = Request(url, data, {"Content-Type": "application/json"})
                    with urlopen(req, timeout=5) as res:
                        body = json.load(res)
                    self.assertEqual(body["request"], inputs["request"])
                    self.assertEqual(body["risk"]["status"], "routine")
                    self.assertNotIn("data_quality", body["risk"])
                    self.assertEqual(body["data_quality"]["level"], level)
                    self.assertEqual(body["data_quality"]["weather_coverage"], 100)
                    self.assertEqual(body["data_quality"], body["diagnostics"]["data_quality"])
                    responses.append(body)
                self.assertEqual(responses[0], responses[2])
            finally:
                server.shutdown()
                thread.join()

    def test_unknown_reasons(self):
        for name, reason in (("garda", "устарел"), ("land-check-team-v3", "Нет пригодного")):
            payload = assessment(**example(name), archive=True)
            self.assertEqual(payload["risk"]["status"], "unknown")
            self.assertIn(reason, payload["risk"]["reasons"][0])
            self.assertEqual(payload["data_quality"]["level"], "low")
            self.assertIn(reason, " ".join(payload["data_quality"]["limitations"]))

    def test_live_unknown_respects_model_expiry(self):
        inputs = example("land-check-team-v3")
        for key in ("weather", "water"):
            inputs[key]["mode"] = "live"
        payload = assessment(**inputs)
        self.assertEqual(calculate_risk(**inputs), payload["risk"])
        self.assertEqual(payload["data_quality"]["level"], "low")
        self.assertEqual(payload["risk"]["status"], "unknown")
        self.assertIn("45 дней", " ".join(payload["risk"]["reasons"]))
        self.assertEqual(payload["risk"]["limitation"].count("45 дней"), 1)
        # The server schedules a retry separately from assessment validity.
        self.assertEqual(payload["risk"]["valid_until"], inputs["request"]["as_of"])
