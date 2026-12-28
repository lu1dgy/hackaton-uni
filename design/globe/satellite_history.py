"""AlgaDoc retrospective Sentinel-2 archives, separate from the live providers.

GET never reaches the network. POST works on private copies and publishes one
complete JSON snapshot after each attempt, even when coverage is partial.
"""
import csv
import hashlib
import json
import shutil
import subprocess
import sys
import threading
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qsl

PROJECT = Path(__file__).resolve().parents[2]
enabled = all((PROJECT / "modules/water" / name).is_file()
              for name in ("history_export.py", "backfill.py"))
if enabled:
    # serve_depth.py also runs directly from the design directory.
    if str(PROJECT) not in sys.path:
        sys.path.insert(0, str(PROJECT))
    from modules.water.history_export import archive, locate
else:
    archive = locate = None

MAX_JOBS = 2
SOURCE_ERROR = "Some satellite data could not be retrieved. Retry to fill gaps."
FAILED = "Satellite update failed. Earlier results are preserved. Please retry."
STORAGE_ERROR = "Could not read or save the local satellite archive."
BAD_ARCHIVE = (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError,
               OverflowError, RecursionError, csv.Error)


def coordinates(lat, lon):
    if (type(lat) not in (int, float) or type(lon) not in (int, float)
            or not -90 <= lat <= 90 or not -180 <= lon <= 180):
        raise ValueError
    # Float round-trip, including at the antimeridian. Normalize signed zero.
    return float(lat) or 0.0, float(lon) or 0.0


def verify(data, point):
    if coordinates(data["site"]["lat"], data["site"]["lon"]) != point:
        raise ValueError("Satellite archive location mismatch")
    json.dumps(data, allow_nan=False)
    return data


def completed(data, partial=False, **metadata):
    if partial or data.get("errors") or any(m["read_error"] for m in data.get("months", [])):
        return dict(metadata, archive=data, status="error", error=SOURCE_ERROR)
    return dict(metadata, archive=data, status="ready")


def seed(source, target):
    """Copy trusted initial CSVs once. Never reset partial work or first retrievals."""
    if target.is_dir():
        return
    with TemporaryDirectory(dir=target.parent) as temp:
        folder = Path(temp) / "seed"
        folder.mkdir()
        if source is not None:
            for path in source.glob("AlgaDoc-*"):
                if path.is_file() and path.suffix in {".csv", ".json"}:
                    shutil.copyfile(path, folder / path.name)
        folder.rename(target)


def progress(folder, state):
    try:
        data = json.loads((folder / "progress.json").read_bytes())
        done, total = data["done"], data["total"]
        if type(done) is int and type(total) is int and 0 <= done <= total:
            return dict(state, done=done, total=total)
    except BAD_ARCHIVE:
        pass  # The catalogue may still be loading.
    return state


def publish(folder, state):
    tmp = folder / "result.tmp"
    tmp.write_text(json.dumps(state, allow_nan=False), encoding="utf-8")
    tmp.replace(folder / "result.json")


class History:
    def __init__(self, cache_dir):
        self.root = Path(cache_dir) / "satellite-history"
        self.lock = threading.Lock()
        self.jobs = {}
        self.stopped = False

    def folder(self, point):
        key = hashlib.sha256(repr(point).encode()).hexdigest()
        return self.root / key

    def previous(self, point, folder):
        path = folder / "result.json"
        if path.is_file():
            state = json.loads(path.read_bytes())
            if state["archive"] is not None:
                verify(state["archive"], point)
            return state
        source = locate(*point)
        if source is None:
            return dict(status="idle", archive=None)
        return completed(verify(archive(source), point))

    def lookup(self, query):
        try:
            if len(query) > 256:
                raise ValueError
            fields = dict(parse_qsl(query, strict_parsing=True, max_num_fields=2))
            if fields.keys() != {"lat", "lon"} or any("_" in v for v in fields.values()):
                raise ValueError
            point = coordinates(float(fields["lat"]), float(fields["lon"]))
        except (TypeError, ValueError, OverflowError):
            return 400, dict(error="Expected WGS84 lat and lon.")
        folder = self.folder(point)
        with self.lock:
            job = self.jobs.get(point)
            if job:
                return 200, progress(folder, job["state"])
            try:
                return 200, self.previous(point, folder)
            except BAD_ARCHIVE:
                return 503, dict(status="error", archive=None, error=STORAGE_ERROR)

    def start(self, body):
        try:
            if not isinstance(body, dict) or body.keys() != {"lat", "lon", "start", "end"}:
                raise ValueError
            point = coordinates(body["lat"], body["lon"])
            start, end = date.fromisoformat(body["start"]), date.fromisoformat(body["end"])
            if ((start.isoformat(), end.isoformat()) != (body["start"], body["end"])
                    or not date(2015, 1, 1) <= start <= end <= datetime.now(UTC).date()):
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            return 400, dict(error="Expected WGS84 coordinates and dates from 2015-01-01 to today (UTC).")
        folder = self.folder(point)
        with self.lock:
            if self.stopped:
                return 503, dict(error="The local server is stopping.")
            if point in self.jobs:
                state = progress(folder, self.jobs[point]["state"])
                if (state["start"], state["end"]) == (body["start"], body["end"]):
                    return 202, state
                return 409, dict(state, error="Another period is loading for this point.")
            if len(self.jobs) >= MAX_JOBS:
                return 429, dict(error="Two satellite updates are running. Please retry shortly.")
            try:
                old = self.previous(point, folder)["archive"]
                state = dict(status="running", archive=old, start=body["start"], end=body["end"])
                folder.mkdir(parents=True, mode=0o700, exist_ok=True)
                seed(locate(*point), folder / "data")
                (folder / "progress.json").unlink(missing_ok=True)
                # A crash, power loss or full disk must not turn an interrupted
                # refresh into a successful search with no usable scenes.
                publish(folder, dict(state, status="error", error=FAILED))
                key = "point-" + folder.name[:20]
                site = old["site"] if old else dict(site_id=key, reservoir_id=key)
                process = subprocess.Popen([
                    sys.executable, "-B", "-m", "modules.water.backfill",
                    # Attach values so argparse accepts coordinates such as -1e-06.
                    f"--lat={point[0]}", f"--lon={point[1]}",
                    "--site-id", site["site_id"], "--reservoir-id", site["reservoir_id"],
                    "--start", state["start"], "--end", state["end"], "--workers", "4",
                    "--progress", str(folder / "progress.json"), str(folder / "data")
                ], cwd=PROJECT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except BAD_ARCHIVE:
                return 503, dict(status="error", error=STORAGE_ERROR)
            thread = threading.Thread(target=self.finish, args=(point, folder, process, state), daemon=True)
            self.jobs[point] = dict(state=state, process=process, thread=thread)
            thread.start()
            return 202, state

    def finish(self, point, folder, process, state):
        result = dict(state, status="error", error=FAILED)
        try:
            code = process.wait()
            if code in (0, 1):
                try:
                    data = verify(archive(folder / "data"), point)
                    result = completed(data, partial=code == 1, start=state["start"], end=state["end"])
                except BAD_ARCHIVE:
                    pass  # Keep the last validated snapshot if the worker failed.
            publish(folder, result)
        except OSError:
            pass  # The interruption notice and prior result are already on disk.
        finally:
            with self.lock:
                del self.jobs[point]

    def stop(self):
        with self.lock:
            self.stopped = True
            jobs = list(self.jobs.values())
        for job in jobs:
            job["process"].terminate()
        for job in jobs:
            job["thread"].join(timeout=3)
            if job["thread"].is_alive():
                job["process"].kill()
                job["thread"].join(timeout=2)
