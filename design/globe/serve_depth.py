"""AlgaDoc loopback server for the atlas, local state and data providers.
Run with Python 3.11 and numpy, rasterio, requests installed:
    python3 design/globe/serve_depth.py --port 8123
The standalone atlas does not depend on this server.
"""
import argparse
import base64
import importlib.util
import json
import math
import mimetypes
import re
import select
import shutil
import socket
import sqlite3
import struct
import sys
import tempfile
import threading
import time
import zlib
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import numpy as np
import rasterio
import requests
from rasterio.enums import Resampling
from rasterio.io import MemoryFile
from rasterio.transform import from_bounds
from rasterio.warp import reproject, transform_bounds

ROOT = Path(__file__).resolve().parent
DATA_DIR = Path.home() / ".cache" / "algadoc"
CACHE = DATA_DIR / "globathy-28919850"
DB = None
MONITOR = None


def local_module(name):
    path = ROOT / (name + ".py")
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("algadoc_" + name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


LIVE = local_module("observations")
STORAGE = local_module("storage")
WORKER = local_module("monitor_worker")
SCENES = local_module("scenes")
SATELLITE = local_module("satellite_history")
OUTLOOK = local_module("outlook")
URL = "https://ndownloader.figshare.com/files/28919850"
ARCHIVE_SIZE = 16_727_583_261
DIRECTORY = 16_530_147_995
LAST_ID = 1_427_688
# ZIP64 directory offsets verified against the pinned v1 archive, DOI
# 10.6084/m9.figshare.13404635.v1. Each folder contains up to 100,000
# unordered IDs. Download one directory slice, not the entire 16.7 GB ZIP.
GROUPS = [
    (3, 16530148084), (14, 16543559483), (12, 16547466926),
    (10, 16561378727), (13, 16575290528), (8, 16589202329),
    (9, 16602613728), (5, 16616126230), (4, 16629537629),
    (6, 16642949028), (7, 16656360427), (0, 16669771826),
    (11, 16683244928), (1, 16698357941), (2, 16712970552),
    (None, 16727583163),
]
RANGES = {group: (start, end) for (group, start), (_, end) in zip(GROUPS, GROUPS[1:])}
AUTO_PACKED, AUTO_TIFF = 70_000_000, 120_000_000
MAX_PACKED, MAX_TIFF = 600_000_000, 700_000_000
MODELS = OrderedDict()  # Small rendered PNGs only. Never cache source TIFFs.
# Serialize raster work, leaving the other server threads free for static assets.
BUSY = threading.Lock()


class Cancelled(Exception):
    pass


class Unavailable(Exception):
    pass


def get_range(start, stop, check=None):
    """Read an exact half-open interval. Refuse a full-file HTTP 200 response."""
    if not (0 <= start < stop <= ARCHIVE_SIZE and stop - start <= 16_000_000):
        raise ValueError("Invalid archive range")
    interval = f"{start}-{stop-1}"
    headers = {"Range": f"bytes={interval}", "Accept-Encoding": "identity"}
    deadline = time.monotonic() + 90
    # Only Figshare's trusted public file and its signed storage redirect.
    with requests.get(URL, headers=headers, stream=True, allow_redirects=False, timeout=(6, 15)) as response:
        location = response.headers.get("Location", "")
        target = urlsplit(location)
        if (not response.is_redirect or target.scheme != "https" or
                target.hostname != "s3-eu-west-1.amazonaws.com" or
                target.path != "/pstorage-npg-968563215/28919850/Bathymetry_Rasters.zip"):
            raise Unavailable
    with requests.get(location, headers=headers, stream=True, allow_redirects=False, timeout=(6, 20)) as response:
        if (response.status_code != 206 or
                response.headers.get("Content-Range") != f"bytes {interval}/{ARCHIVE_SIZE}" or
                int(response.headers.get("Content-Length", -1)) != stop-start):
            raise Unavailable
        data = bytearray()
        for chunk in response.iter_content(262144):
            if check:
                check()
            if time.monotonic() > deadline:
                raise TimeoutError
            if len(data) + len(chunk) > stop-start:
                raise Unavailable
            data.extend(chunk)
        if len(data) != stop-start:
            raise Unavailable
        return data


def directory(group, check=None):
    start, stop = RANGES[group]
    file = CACHE / f"dir-{group}.bin"
    if file.is_file() and file.stat().st_size == stop - start:
        return file.read_bytes()
    raw = get_range(start, stop, check)
    if not raw.startswith(b"PK\x01\x02") or raw[46:65] != b"Bathymetry_Rasters/":
        raise Unavailable
    CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as tmp:
        tmp.write(raw)
    Path(tmp.name).replace(file)
    return raw


def member(lake, check=None):
    """Locate a TIFF using the central directory, including 64-bit offsets."""
    data = directory((lake - 1) // 100000, check)
    suffix = f"/{lake}_bathymetry.tif".encode("ascii")
    pos = data.find(suffix)
    if pos < 0:
        raise Unavailable
    entry = data.rfind(b"PK\x01\x02", max(0, pos - 200), pos)
    if entry < 0:
        raise ValueError
    crc, packed, size, n, m = struct.unpack_from("<IIIHH", data, entry+16)
    name = data[entry+46:entry+46+n]
    if not name.endswith(suffix) or struct.unpack_from("<H", data, entry+10)[0] != 8:
        raise ValueError
    offset, = struct.unpack_from("<I", data, entry+42)
    if offset == 0xFFFFFFFF:
        extra = data[entry+46+n:entry+46+n+m]
        while extra:
            kind, length = struct.unpack_from("<HH", extra)
            if kind == 1 and length >= 8:  # sizes fit in 32 bits, only offset is extended
                offset, = struct.unpack_from("<Q", extra, 4)
                break
            extra = extra[4+length:]
        else:
            raise ValueError
    if offset + packed > DIRECTORY:
        raise ValueError
    return name, offset, crc, packed, size


def stream_tiff(info, output, check):
    """Inflate bounded HTTP ranges directly to disk and verify the ZIP CRC."""
    name, offset, crc, packed, size = info
    if not (0 < packed <= MAX_PACKED and 0 < size <= MAX_TIFF):
        raise ValueError
    cursor, stop = offset, min(DIRECTORY, offset + packed + 1024)
    decoder = zlib.decompressobj(-15)
    written = checksum = 0
    while cursor < stop:
        check()
        end = min(cursor + 12_000_000, stop)
        raw = get_range(cursor, end, check)
        start = 0
        if cursor == offset:
            n, m = struct.unpack_from("<HH", raw, 26)
            start = 30+n+m
            if raw[:4] != b"PK\x03\x04" or raw[30:30+n] != name or start > 1024:
                raise ValueError
            stop = offset + start + packed
            if stop > DIRECTORY:
                raise ValueError
        chunk = memoryview(raw)[start:stop-cursor]
        while chunk:
            check()
            block = decoder.decompress(chunk, min(1024*1024, size-written+1))
            if written + len(block) > size or decoder.unused_data:
                raise ValueError
            written += output.write(block)
            checksum = zlib.crc32(block, checksum)
            chunk = decoder.unconsumed_tail
        cursor = end
    if not decoder.eof or written != size or checksum != crc:
        raise ValueError


def render(source):
    """Return north-up WGS84 outer bounds and a single-band depth PNG."""
    with rasterio.Env(GDAL_CACHEMAX=32*1024*1024, GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"), \
            rasterio.open(source, driver="GTiff") as src:
        if (src.count != 1 or not src.crs or src.dtypes[0] != "float32" or
                src.width * src.height > 1_000_000_000 or
                src.block_shapes[0][0] * src.block_shapes[0][1] > 4_000_000):
            raise ValueError
        west, south, east, north = transform_bounds(src.crs, "EPSG:4326", *src.bounds)
        factor = min(1, 1024 / max(src.width, src.height))
        width, height = max(1, round(src.width*factor)), max(1, round(src.height*factor))
        grid = np.zeros((height, width), dtype=np.float32)
        reproject(rasterio.band(src, 1), grid, src_nodata=src.nodata, dst_nodata=0,
                  dst_crs="EPSG:4326", dst_transform=from_bounds(west, south, east, north, width, height),
                  resampling=Resampling.bilinear, warp_mem_limit=32)
    water = np.isfinite(grid) & (grid > 0)
    if not water.any():
        raise Unavailable
    maximum = float(grid[water].max())
    values = np.zeros_like(grid, dtype=np.uint8)
    values[water] = np.clip(np.rint(grid[water] * 255 / maximum), 1, 255)
    with MemoryFile() as png:
        with png.open(driver="PNG", width=width, height=height, count=1, dtype="uint8",
                      transform=from_bounds(west, south, east, north, width, height)) as dst:
            dst.write(values, 1)
        image = base64.b64encode(png.read()).decode("ascii")
    return dict(west=west, south=south, east=east, north=north, maxDepth=maximum, image=image)


def load(lake, confirmed, check):
    if lake in MODELS:
        MODELS.move_to_end(lake)
        return 200, MODELS[lake]
    check()
    key = f"28919850-v1-{lake}"
    if DB:
        cached = DB.get("depth", key)
        if cached:
            return 200, cached
    info = member(lake, check)
    packed, size = info[-2:]
    mb = (packed + 999999) // 1_000_000
    if packed > MAX_PACKED or size > MAX_TIFF:
        return 413, dict(megabytes=mb, error="This model exceeds the 600 MB download or 700 MB TIFF limit.")
    if not confirmed and (packed > AUTO_PACKED or size > AUTO_TIFF):
        return 200, dict(megabytes=mb, needsConfirmation=True)
    check()
    with tempfile.TemporaryDirectory(prefix="algadoc-") as folder:
        if shutil.disk_usage(folder).free < size + 256_000_000:
            return 507, dict(error="Not enough free space for this depth model.")
        source = Path(folder) / "depth.tif"
        with source.open("xb") as output:
            stream_tiff(info, output, check)
        check()
        result = render(source)
    if DB:
        DB.put("depth", key, result)
    MODELS[lake] = result
    if len(MODELS) > 12:
        MODELS.popitem(last=False)
    return 200, result


class AtlasServer(ThreadingHTTPServer):
    # A single cold start requests dozens of textures and terrain files.
    # Allow several browsers to start together even during a raster read.
    request_queue_size = 128

    def __init__(self, *args, **kwargs):
        self.satellite = SATELLITE.History(DATA_DIR) if SATELLITE and SATELLITE.enabled else None
        super().__init__(*args, **kwargs)

    def server_close(self):
        if self.satellite:
            self.satellite.stop()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    server_version = "AlgaDoc"
    sys_version = ""
    timeout = 15

    def log_request(self, code="-", size="-"):
        # Observation query strings contain the selected coordinates.
        if getattr(self, "path", "").startswith(("/observations/", "/scenes")):
            self.log_message("%s %s %s", self.command, self.path.partition("?")[0], code)
        else:
            super().log_request(code, size)

    def headers_for(self, status, mime, length):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(length))
        if self.path.startswith(("/observations/", "/depth/", "/scenes", "/workspace", "/monitoring")):
            self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.end_headers()

    def reply(self, http_status, /, **fields):
        body = json.dumps(fields, allow_nan=False).encode()
        self.headers_for(http_status, "application/json", len(body))
        self.wfile.write(body)

    def depth(self, lake, confirmed):
        if lake > LAST_ID:
            return self.reply(404, error="No GLOBathy model for this lake.")
        if not BUSY.acquire(timeout=1):
            return self.reply(503, error="Another depth map is loading. Please try again.")
        deadline = time.monotonic() + (440 if confirmed else 85)

        def check():
            if time.monotonic() > deadline:
                raise TimeoutError
            if select.select([self.connection], [], [], 0)[0]:
                if not self.connection.recv(1, socket.MSG_PEEK):
                    raise Cancelled
        try:
            status, result = load(lake, confirmed, check)
        except Cancelled:
            return
        except (TimeoutError, requests.Timeout):
            return self.reply(504, error="GLOBathy request timed out.")
        except (OSError, Unavailable, ValueError, zlib.error, struct.error, rasterio.errors.RasterioError):
            return self.reply(502, error="Depth model unavailable.")
        finally:
            BUSY.release()
        self.reply(status, **result)

    def do_GET(self):
        try:
            self.route()
        except sqlite3.Error:
            return self.reply(503, error="Local storage unavailable.")
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            # The viewer may cancel a pending model when switching lakes.
            return

    do_POST = do_GET

    def json_body(self, limit, too_large):
        if self.headers.get_content_type() != "application/json":
            return self.reply(415, error="Use application/json.")
        lengths = self.headers.get_all("Content-Length", [])
        if (self.headers.get("Transfer-Encoding") or len(lengths) != 1
                or not re.fullmatch(r"[0-9]{1,10}", lengths[0])):
            return self.reply(400, error="Invalid request length.")
        size = int(lengths[0])
        if size > limit:
            return self.reply(413, error=too_large)
        try:
            raw = self.rfile.read(size)
            if len(raw) != size:
                raise ValueError
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError
            return data
        except (ValueError, RecursionError):
            return self.reply(400, error="Expected a JSON object.")

    def workspace(self):
        if DB is None:
            return self.reply(503, error="Local storage unavailable.")
        change = None
        if self.command == "POST":
            change = self.json_body(4 * 1024 * 1024, "Workspace exceeds 4 MiB.")
            if change is None:
                return
        try:
            status, result = DB.workspace(change)
        except (ValueError, RecursionError):
            return self.reply(400, error="Invalid workspace state or revision.")
        if MONITOR and change is not None and status == 200:
            MONITOR.changed()
        return self.reply(status, **result)

    def route(self):
        host = self.headers.get("Host", "").lower()
        port = self.server.server_port
        if (host not in {f"127.0.0.1:{port}", f"localhost:{port}"} or
                self.headers.get("Origin", "http://" + host) != "http://" + host or
                self.headers.get("Sec-Fetch-Site") in {"cross-site", "same-site"}):
            return self.reply(403, error="Local requests only.")
        if self.path == "/workspace":
            return self.workspace()
        if self.path.partition("?")[0] == "/observations/outlook":
            if not OUTLOOK or not OUTLOOK.enabled:
                return self.reply(503, error="Outlook unavailable.")
            body = None
            if self.command == "POST":
                if "?" in self.path:
                    return self.reply(400, error="Use a JSON body.")
                body = self.json_body(256, "Outlook request too large.")
                if not isinstance(body, dict):
                    return
            status, result = OUTLOOK.lookup(self.path.partition("?")[2], DATA_DIR, body)
            return self.reply(status, **result)
        if self.path.partition("?")[0] == "/observations/satellite":
            service = self.server.satellite
            if not service:
                return self.reply(503, error="Satellite history unavailable.")
            if self.command == "POST":
                if "?" in self.path:
                    return self.reply(400, error="Pass coordinates and dates in the JSON body.")
                body = self.json_body(1024, "Satellite request exceeds 1 KiB.")
                if body is None:
                    return
                status, result = service.start(body)
            else:
                status, result = service.lookup(self.path.partition("?")[2])
            return self.reply(status, **result)
        if self.command != "GET":
            return self.reply(405, error="Only GET is supported here.")
        if self.path.partition("?")[0] == "/observations/coastal":
            try:
                from modules.outlook import coastal
                status, result = coastal.lookup(self.path.partition("?")[2], DATA_DIR)
            except (ImportError, OSError):
                return self.reply(503, status="unavailable", reason="service")
            return self.reply(status, **result)
        if self.path == "/monitoring":
            if MONITOR:
                return self.reply(200, **MONITOR.snapshot())
            return self.reply(200, enabled=False, interval_seconds=0, checks=[], history=[], updates=[])
        if self.path.partition("?")[0] == "/scenes":
            if SCENES is None:
                return self.reply(503, error="Image service unavailable.")
            status, result = SCENES.lookup(self.path.partition("?")[2], DATA_DIR)
            return self.reply(status, **result)
        if self.path == "/depth/status":
            return self.reply(200, enabled=True)
        if self.path == "/observations/status":
            flags = LIVE.status() if LIVE else dict(enabled=False, risk=False)
            return self.reply(200, scenes=SCENES is not None, outlook=bool(OUTLOOK and OUTLOOK.enabled),
                              satellite_history=self.server.satellite is not None, **flags)
        if self.path.startswith("/observations/"):
            route, _, query = self.path.partition("?")
            if route not in {"/observations/weather", "/observations/water",
                             "/observations/risk", "/observations/history"}:
                return self.reply(404, error="Unknown observation type.")
            if LIVE is None:
                return self.reply(503, error="The live observation module is not installed.")
            status, result = LIVE.lookup(route.split("/")[-1], query)
            return self.reply(status, **result)
        if self.path.startswith("/depth/"):
            match = re.fullmatch(r"/depth/([1-9][0-9]{0,6})(\?large=1)?", self.path)
            if not match:
                return self.reply(400, error="Expected a positive HydroLAKES ID.")
            return self.depth(int(match[1]), bool(match[2]))

        # No directory listing, hidden files, Python source or paths outside this folder.
        path = unquote(self.path.partition("?")[0])
        if path == "/":
            path = "/index.html"
        if path in ("/AlgaDoc-logo/AlgaDoc-logo.svg", "/AlgaDoc-logo/AlgaDoc-logo-inverse.svg"):
            logo = ROOT.parent / path[1:]
            self.headers_for(200, "image/svg+xml", logo.stat().st_size)
            self.wfile.write(logo.read_bytes())
            return
        if not re.fullmatch(r"/(?:[a-zA-Z0-9_-][a-zA-Z0-9_.-]*/)*[a-zA-Z0-9_-][a-zA-Z0-9_.-]*", path):
            return self.reply(404, error="Not found.")
        try:
            file = (ROOT / path[1:]).resolve(strict=True)
        except (OSError, RuntimeError):
            return self.reply(404, error="Not found.")
        if (not file.is_relative_to(ROOT) or not file.is_file() or
                file.suffix.lower() not in {".html", ".js", ".css", ".json", ".png", ".jpg", ".webp",
                                            ".bin", ".svg", ".woff", ".woff2", ".ttf", ".otf", ".ico", ".txt"}):
            return self.reply(404, error="Not found.")
        with file.open("rb") as stream:
            self.headers_for(200, mimetypes.guess_type(file.name)[0] or "application/octet-stream",
                             file.stat().st_size)
            shutil.copyfileobj(stream, self.wfile)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8123)
    parser.add_argument("--open-history", action="store_true", help="Open the satellite archive in a browser")
    parser.add_argument("--cache-dir", type=Path, help="Isolate all server data in this directory")
    parser.add_argument("--monitor-interval", type=float, default=300,
                        help="Subscription check interval in seconds (default 300, 0 disables checks)")
    args = parser.parse_args()
    if not math.isfinite(args.monitor_interval) or not 0 <= args.monitor_interval <= threading.TIMEOUT_MAX:
        parser.error("Invalid monitoring interval")
    if args.cache_dir:
        DATA_DIR = CACHE = args.cache_dir.expanduser().resolve()
    if STORAGE:
        DB = STORAGE.Store(DATA_DIR)
        if LIVE:
            LIVE.STORE = DB
    with AtlasServer(("127.0.0.1", args.port), Handler) as server:
        if DB and WORKER and LIVE and LIVE.status()["risk"] and args.monitor_interval:
            MONITOR = WORKER.MonitorWorker(DB, LIVE.lookup, args.monitor_interval)
            MONITOR.start()
        print(f"AlgaDoc at http://127.0.0.1:{server.server_port}/", flush=True)
        if args.open_history:
            import webbrowser
            webbrowser.open(f"http://127.0.0.1:{server.server_port}/#satellite/kinneret-tal-a")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if MONITOR:
                MONITOR.stop()
