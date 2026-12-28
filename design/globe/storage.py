"""Local AlgaDoc state, point history and bounded, disposable response caches."""
import json
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

FIELDS = {"following": list, "read": list, "updates": list, "saved": dict, "marks": list,
          "demo": bool, "actions": list}
DEPTH_LIMIT = 64 * 1024 * 1024


def encode(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":"))


class Store:
    def __init__(self, folder):
        self.path = Path(folder) / "algadoc.sqlite3"
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path.touch(mode=0o600, exist_ok=True)
        with self.connection() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS workspace(
                    id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, state TEXT);
                INSERT OR IGNORE INTO workspace VALUES(1, 0, NULL);
                CREATE TABLE IF NOT EXISTS cache(
                    kind TEXT NOT NULL, key TEXT NOT NULL, expires REAL,
                    touched REAL NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(kind, key));
                CREATE TABLE IF NOT EXISTS samples(
                    lat REAL NOT NULL, lon REAL NOT NULL, stamp REAL NOT NULL,
                    metric TEXT NOT NULL, scene TEXT NOT NULL, sample TEXT NOT NULL,
                    PRIMARY KEY(lat, lon, stamp, metric, scene));
                CREATE TABLE IF NOT EXISTS monitor_checks(
                    id INTEGER PRIMARY KEY, site_key TEXT NOT NULL, checked_at TEXT NOT NULL,
                    status TEXT, error TEXT, last_status TEXT);
                CREATE INDEX IF NOT EXISTS monitor_by_site ON monitor_checks(site_key, id);
                CREATE TABLE IF NOT EXISTS monitor_updates(
                    event_id TEXT PRIMARY KEY, site_key TEXT NOT NULL, payload TEXT NOT NULL);
            """)

    @contextmanager
    def connection(self):
        # ThreadingHTTPServer workers never share SQLite connections.
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            yield db

    def workspace(self, change=None):
        with self.connection() as db:
            status = 200
            if change is not None:
                if (not isinstance(change, dict) or set(change) != {"state", "revision"}
                        or type(change["revision"]) is not int or not 0 <= change["revision"] < 2**53):
                    raise ValueError
                state = change["state"]
                if not isinstance(state, dict) or any(
                        key not in FIELDS or not isinstance(value, FIELDS[key]) for key, value in state.items()):
                    raise ValueError
                # A tab left open across an upgrade doesn't know the actions
                # field. Its next weather refresh must not erase the log.
                if "actions" not in state:
                    db.execute("BEGIN IMMEDIATE")
                    raw = db.execute("SELECT state FROM workspace WHERE id=1").fetchone()[0]
                    old = json.loads(raw) if raw else {}
                    if "actions" in old:
                        state = dict(state, actions=old["actions"])
                # The revision check and update are one statement. A conflicting
                # writer receives the winning state from this same transaction.
                updated = db.execute("UPDATE workspace SET revision=revision+1,state=? WHERE id=1 AND revision=?",
                                     (encode(state), change["revision"]))
                if updated.rowcount != 1:
                    status = 409
            revision, state = db.execute("SELECT revision,state FROM workspace WHERE id=1").fetchone()
            return status, dict(revision=revision, state=json.loads(state) if state else None)

    def get(self, kind, key):
        with self.connection() as db:
            row = db.execute("SELECT payload FROM cache WHERE kind=? AND key=? AND (expires IS NULL OR expires>?)",
                             (kind, key, time.time())).fetchone()
            if not row:
                return None
            if kind == "depth":
                db.execute("UPDATE cache SET touched=? WHERE kind=? AND key=?", (time.time(), kind, key))
            return json.loads(row[0])

    def put(self, kind, key, block, ttl=None):
        now = time.time()
        with self.connection() as db:
            db.execute("DELETE FROM cache WHERE expires<=?", (now,))
            db.execute("INSERT OR REPLACE INTO cache VALUES(?,?,?,?,?)",
                       (kind, key, now + ttl if ttl is not None else None, now, encode(block)))
            if kind == "depth":
                # Bound the rendered JSON (base64 PNG included), never raw TIFFs.
                db.execute("""DELETE FROM cache WHERE rowid IN (
                    SELECT id FROM (
                        SELECT rowid AS id, SUM(length(payload)) OVER (
                           ORDER BY touched DESC, rowid DESC) AS bytes FROM cache WHERE kind='depth')
                    WHERE bytes > ?)""", (DEPTH_LIMIT,))
                return
            db.execute("""DELETE FROM cache WHERE rowid IN
                (SELECT rowid FROM cache WHERE kind=? ORDER BY touched DESC LIMIT -1 OFFSET 256)""", (kind,))
            if kind != "water":
                return
            point = block["lat"], block["lon"]
            for sample in block["observations"]:
                item = dict(sample)
                item.setdefault("available_at", block["available_at"])
                item.setdefault("source", block["source"])
                stamp = datetime.fromisoformat(item["observed_at"]).timestamp()
                db.execute("INSERT OR IGNORE INTO samples VALUES(?,?,?,?,?,?)",
                           (*point, stamp, item["metric"], item.get("scene_id") or "", encode(item)))
            db.execute("""DELETE FROM samples WHERE rowid IN (
                SELECT rowid FROM samples WHERE lat=? AND lon=? ORDER BY stamp DESC LIMIT -1 OFFSET 256)""", point)

    def history(self, lat, lon):
        with self.connection() as db:
            return [json.loads(row[0]) for row in db.execute(
                "SELECT sample FROM samples WHERE lat=? AND lon=? ORDER BY stamp DESC", (lat, lon))]
