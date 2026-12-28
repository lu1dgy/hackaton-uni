"""Server-side AlgaDoc monitoring. The browser remains the sole writer of workspace state."""
import json
import logging
import math
import threading
import time
from datetime import UTC, datetime
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import urlencode

INTERVAL = 300
STATUSES = ("routine", "watch", "priority", "unknown")
SITE_FIELDS = ("name", "country", "x", "y", "lakeId", "depth", "volumeSource", "reservoir_id")


def fixed(value):
    # Match Number.toFixed(6), including halfway cases and signed zero.
    return str(Decimal.from_float(float(value or 0)).quantize(Decimal("0.000001"), ROUND_HALF_UP))


def subscriptions(state):
    """Match streams.key and streams.pack for real, finite WGS84 points."""
    sites = {}
    for s in state.get("following", []):
        if not isinstance(s, dict) or s.get("demo") or s.get("mode") in ("demo", "simulation"):
            continue
        if not all(type(s.get(k)) in (int, float) and -bound <= s[k] <= bound
                   for k, bound in (("x", 180), ("y", 90))):
            continue
        lake = s.get("lakeId") or "point"
        if type(lake) not in (str, int, float) or len(str(lake)) > 128:
            continue
        if type(lake) is float and lake.is_integer():
            lake = int(lake)
        coords = fixed(s["y"]) + "," + fixed(s["x"])
        key = f"{lake}@{coords}"
        rid = s.get("reservoir_id") or (f"hydrolakes-{lake}" if s.get("lakeId") else key)
        if (not isinstance(rid, str) or not rid.strip() or not rid.isprintable()
                or len(rid) > 128 or rid.lower() == "demo" or rid.lower().startswith("demo-")):
            continue
        site = {k: s[k] for k in SITE_FIELDS if k in s}
        sites[key] = dict(site, reservoir_id=rid)
    return sites


def workspace(db):
    raw = db.execute("SELECT state FROM workspace WHERE id=1").fetchone()[0]
    return json.loads(raw) if raw else {}


def previous_status(db, state, key):
    row = db.execute("""SELECT last_status, checked_at FROM monitor_checks
                      WHERE site_key=? ORDER BY id DESC LIMIT 1""", (key,)).fetchone()
    if not row or not row[0]:
        saved = state.get("saved", {}).get(key)
        value = saved.get("lastStatus") if isinstance(saved, dict) else None
        return value if value in STATUSES else None
    value, checked = row
    # An open browser may have already recorded an intervening transition.
    # A stale saved.lastStatus alone cannot override a newer server check.
    latest = datetime.fromisoformat(checked)
    for event in state.get("updates", []):
        if (not isinstance(event, dict) or event.get("live") is not True
                or not str(event.get("id")).startswith(key + "/risk/")
                or event.get("status") not in STATUSES):
            continue
        try:
            when = datetime.fromisoformat(event["asOf"])
            if when > latest:
                latest, value = when, event["status"]
        except (KeyError, ValueError, TypeError):
            continue
    return value


class MonitorWorker:
    """One slow point at a time, sharing the API's provider limits, cache and in-flight jobs."""

    def __init__(self, store, lookup, interval_seconds=INTERVAL):
        if not math.isfinite(interval_seconds) or interval_seconds <= 0:
            raise ValueError("Monitoring interval must be positive")
        self.store = store
        self.lookup = lookup
        self.interval = interval_seconds
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread = threading.Thread(target=self._run, name="AlgaDoc-monitor", daemon=True)
        self._next = {}

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._wake.set()
        self._thread.join(timeout=2)

    def changed(self):
        # A subscription can be created while the browser is about to close.
        self._wake.set()

    def snapshot(self):
        with self.store.connection() as db:
            db.execute("BEGIN")
            state = workspace(db)
            enabled = self._thread.is_alive() and not self._stop.is_set() and not state.get("demo")
            sites = subscriptions(state) if not state.get("demo") else {}
            history = [dict(key=k, checked_at=t, status=s, error=e)
                       for k, t, s, e in db.execute("""
                SELECT site_key, checked_at, status, error FROM monitor_checks ORDER BY id DESC""")
                       if k in sites]
            latest = {}
            for row in history:
                latest.setdefault(row["key"], row)
            updates = [json.loads(raw) for k, raw in db.execute(
                "SELECT site_key, payload FROM monitor_updates ORDER BY rowid DESC LIMIT 50") if k in sites]
        return dict(enabled=enabled, interval_seconds=self.interval, checks=list(latest.values()),
                    history=history, updates=updates)

    def _run(self):
        while not self._stop.is_set():
            self._wake.clear()
            try:
                delay = self._cycle()
            except Exception:
                # A transient locked disk or failed provider must not terminate monitoring.
                logging.exception("AlgaDoc monitoring cycle interrupted")
                delay = min(self.interval, 30)
            self._wake.wait(delay)

    def _cycle(self):
        with self.store.connection() as db:
            state = workspace(db)
            sites = subscriptions(state)
            stale = {r[0] for r in db.execute("SELECT DISTINCT site_key FROM monitor_checks")} - sites.keys()
            if stale:
                # Re-read after acquiring the write lock in case a subscription was restored.
                db.execute("BEGIN IMMEDIATE")
                stale -= subscriptions(workspace(db)).keys()
                for key in stale:
                    db.execute("DELETE FROM monitor_checks WHERE site_key=?", (key,))
                    db.execute("DELETE FROM monitor_updates WHERE site_key=?", (key,))
        if state.get("demo"):
            self._next.clear()
            return self.interval
        self._next = {k: t for k, t in self._next.items() if k in sites}
        for key, site in sites.items():
            if self._stop.is_set() or self._wake.is_set():
                break
            if self._next.get(key, 0) > time.monotonic():
                continue
            self._next[key] = time.monotonic() + self.interval
            self._check(key, site)
        return min((max(0, when - time.monotonic()) for when in self._next.values()), default=self.interval)

    def _check(self, key, site):
        query = urlencode(dict(lat=fixed(site["y"]), lon=fixed(site["x"]), reservoir_id=site["reservoir_id"]))
        card, scene, error = None, "empty", None
        try:
            code, result = self.lookup("risk", query)
            if self._stop.is_set():
                return
            if code != 200:
                error = f"HTTP {code}: {result.get('error') or 'Assessment unavailable.'}"
            elif result.get("mode") != "live" or result.get("status") not in STATUSES:
                error = "Invalid live assessment."
            else:
                # Risk does not expose the scene timestamp. The same water input is
                # already cached by lookup('risk'). Never substitute an older history row.
                code, water = self.lookup("water", query)
                if code != 200:
                    error = f"HTTP {code}: Water input unavailable."
                elif (water.get("mode") != "live" or
                      water["available_at"] != result["input_times"]["water"]):
                    error = "Water input changed during assessment."
                else:
                    scene = next((o["observed_at"] for o in water["observations"]
                                  if o["metric"] == "ndci" and o["unit"] == "1"
                                  and type(o["value"]) in (int, float) and math.isfinite(o["value"])), "empty")
                    card = result
        except Exception:
            error = "Assessment unavailable."
        if not self._stop.is_set():
            self._record(key, site, card, scene, error)

    def _record(self, key, site, card, scene, error):
        checked = datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
        with self.store.connection() as db:
            # Do not hold a database write lock while the providers are running.
            db.execute("BEGIN IMMEDIATE")
            state = workspace(db)
            if state.get("demo") or subscriptions(state).get(key) != site:
                return
            previous = previous_status(db, state, key)
            status = card["status"] if card else None
            db.execute("""INSERT INTO monitor_checks(site_key, checked_at, status, error, last_status)
                       VALUES(?,?,?,?,?)""", (key, checked, status, error, status or previous))
            db.execute("""DELETE FROM monitor_checks WHERE id IN (
                       SELECT id FROM monitor_checks WHERE site_key=? ORDER BY id DESC LIMIT -1 OFFSET 24)""",
                       (key,))
            if not status or status == previous or (not previous and status not in ("watch", "priority")):
                return
            event_id = f"{key}/risk/{previous or 'first'}/{status}/{scene}"
            if any(isinstance(e, dict) and e.get("id") == event_id for e in state.get("updates", [])):
                return
            update = dict(id=event_id, live=True, site=site, asOf=card["as_of"], quality=card.get("data_quality"),
                          previous=previous, reason=card.get("summary") or " ".join(card["reasons"]), status=status)
            db.execute("INSERT OR IGNORE INTO monitor_updates VALUES(?,?,?)",
                       (event_id, key, json.dumps(update, allow_nan=False, separators=(",", ":"))))
            db.execute("""DELETE FROM monitor_updates WHERE rowid IN (
                       SELECT rowid FROM monitor_updates ORDER BY rowid DESC LIMIT -1 OFFSET 50)""")
