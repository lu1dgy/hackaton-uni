"""Small local check of regional IMS stations. Never write authorization or raw responses."""
import datetime as dt
import getpass
import math
import re
import sys
import time

import requests

ROOT = "https://api.ims.gov.il/v1/envista/stations"
STANDARD = dt.timezone(dt.timedelta(hours=2))
NORTH = re.compile(r"AF[EI]Q|AFEK|AKKO|ACRE|NAHARI|NAHARIYYA|SHAVE|SHAV[EI] |EVRON|KABRI|YAGUR|EN HAMIFRA|HAIFA|YEHI.AM|KEFAR MAS|KFAR MAS|AHIHU|KURDANI|REGBA|SHLOMI", re.I)


def accepted(row):
    return (row.get("valid") is True and row.get("status") == 1 and
            type(row.get("value")) in (int, float) and math.isfinite(row["value"]))


def summarize(data, now):
    entry = data[-1]
    # IMS documentation specifies standard UTC+2 even if the string says UTC+3.
    when = dt.datetime.fromisoformat(entry["datetime"].replace("Z", "+00:00")).replace(tzinfo=STANDARD)
    minutes = (now - when).total_seconds() / 60
    good = sorted(c["name"] for c in entry["channels"] if accepted(c))
    # Local screening rule for this check, not a delivery guarantee from IMS.
    reason = "current" if 0 <= minutes <= 90 and good else "excluded"
    return when.isoformat(), round(minutes, 1), reason, good if reason == "current" else []


def check(token):
    with requests.Session() as s:
        s.trust_env = False
        s.headers["Authorization"] = "ApiToken " + token

        def fetch(suffix):
            r = s.get(ROOT + suffix, allow_redirects=False, timeout=(6, 12))
            if r.status_code != 200:
                raise ValueError("IMS HTTP " + str(r.status_code))
            return r.json()
        records = fetch("")
        active = [r for r in records if r.get("active") is True]
        print("IMS registry", len(records), "active", len(active), flush=True)
        selected = [r for r in active if NORTH.search(r["name"]) and not r["name"].endswith("_1m")]
        print([(r["stationId"], r["name"]) for r in selected], flush=True)
        for r in selected[:8]:
            time.sleep(1)
            sid = int(r["stationId"])
            items = fetch(f"/{sid}/data/latest").get("data", [])
            if items:
                print(r["name"], *summarize(items, dt.datetime.now(STANDARD)), flush=True)
            else:
                print(r["name"], "no data", flush=True)


if __name__ == "__main__":
    if not sys.stdin.isatty():
        sys.exit("An interactive terminal is required.")
    try:
        check(getpass.getpass("IMS token (hidden) ").strip())
    except requests.RequestException as exc:
        sys.exit(type(exc).__name__)
    except ValueError as exc:
        sys.exit(str(exc) if str(exc).startswith("IMS HTTP ") else "Invalid response")
