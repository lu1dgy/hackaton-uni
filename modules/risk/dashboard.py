"""Локальная панель AlgaDoc. Только чтение файлов проекта."""
import argparse
import json
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .engine import analyze, load_settings, ui_payload
from .validation import number
from .operator_checks import load_catalog, operator_checks

HERE = Path(__file__).resolve().parent
TASKS = HERE.parents[1] / "tasks"
LIMITS = {"ndci_level": (-1, 1), "ndci_increase": (0.000001, 2),
          "quality_fresh_hours": (0, 8760), "max_observation_age_hours": (1, 8760)}


def evaluate(row, changes=None):
    if not isinstance(row, dict) or not isinstance(row.get("request"), dict):
        raise ValueError("Ожидается один объект с блоком request.")
    cfg = load_settings()
    for key, value in (changes or {}).items():
        if key not in LIMITS or not number(value) or not LIMITS[key][0] <= value <= LIMITS[key][1]:
            raise ValueError(f"Недопустимая настройка {key}")
        cfg[key] = value
    inputs = {key: row.get(key) for key in ("request", "weather", "water")}
    risk, diagnostics = analyze(**inputs, archive=True, settings=cfg)
    if "operator" in row:
        inputs["operator"] = row["operator"]
    op = inputs.get("operator") or {}
    checks = operator_checks(inputs["request"], op.get("site_id"), op.get("samples"),
                             op.get("lab_results"), op.get("filter_log"), op.get("catalog"))
    return dict(inputs=inputs, settings=cfg, diagnostics=diagnostics, operator_checks=checks,
                **ui_payload(inputs["request"], risk, diagnostics))


def catalog(*, include_examples=False):
    items = []
    if include_examples:
        cases = HERE / "examples" / "AlgaDoc-checks.json"
        if cases.is_file():
            for case in json.loads(cases.read_text(encoding="utf-8-sig")):
                items.append(dict(group="operator", scenario=case["scenario"], **evaluate(case["inputs"])))
        demo = HERE / "examples" / "AlgaDoc-C01.json"
        if demo.is_file():
            row = json.loads(demo.read_text(encoding="utf8"))
            items.append(dict(group="operator", scenario="C01 · Microcystis aeruginosa", **evaluate(row)))
        for name in ("biwa-team-v3", "kinneret-team-v3", "garda", "land-check-team-v3"):
            path = HERE / "examples" / f"AlgaDoc-{name}.json"
            if path.is_file():
                row = json.loads(path.read_text(encoding="utf-8-sig"))
                items.append(dict(group="team", **evaluate(row)))
    for name in ("real", "checks", "demo"):
        for row in json.loads((TASKS / (name + ".json")).read_text(encoding="utf-8-sig")):
            items.append(dict(group=name, scenario=row.get("scenario"), **evaluate(row)))
    return items


class Handler(BaseHTTPRequestHandler):
    def respond(self, code, payload, mime="application/json"):
        if not isinstance(payload, bytes):
            payload = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def allowed(self):
        address = f"127.0.0.1:{self.server.server_port}"
        return (self.headers.get("Host") == address and
                self.headers.get("Origin", "http://" + address) == "http://" + address)

    def do_GET(self):
        if not self.allowed():
            return self.send_error(403)
        if self.path == "/catalog":
            return self.respond(200, catalog(include_examples=True))
        if self.path == "/reference":
            return self.respond(200, load_catalog())
        if self.path == "/favicon.ico":
            return self.respond(204, b"", "image/x-icon")
        assets = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                  "/style.css": ("style.css", "text/css")}
        if self.path not in assets:
            return self.send_error(404)
        filename, mime = assets[self.path]
        self.respond(200, (HERE / "panel" / filename).read_bytes(), mime)

    def do_POST(self):
        if not self.allowed() or self.headers.get_content_type() != "application/json":
            return self.send_error(403)
        if self.path != "/evaluate":
            return self.send_error(404)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 2000000:
                raise ValueError("Максимальный размер запроса 2 МБ.")
            data = json.loads(self.rfile.read(length))
            self.respond(200, evaluate(data["inputs"], data.get("settings")))
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError) as exc:
            self.respond(400, {"error": f"Проверьте входные данные. {exc}"})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"AlgaDoc  {url}   Ctrl+C to stop", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
