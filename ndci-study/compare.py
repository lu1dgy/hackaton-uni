"""Run with Python 3.11+ in any directory. Only writes the pair comparison CSV."""
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal as D
from itertools import pairwise
from pathlib import Path
import csv
import io
import json
import sys
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from modules.risk.model import classify

cfg = json.loads((HERE.parent / "modules/risk/config.json").read_text(encoding="utf-8-sig"))
archive = Path(sys.argv[1]) if len(sys.argv)>1 else (
    Path.home() / "Downloads/Telegram Desktop/AlgaDoc-handoff-2026-12-27-v3.zip")
groups = defaultdict(list)
with zipfile.ZipFile(archive) as z:
    name, = [n for n in z.namelist() if n.endswith("/history/AlgaDoc-NDCI.csv")]
    for r in csv.DictReader(io.StringIO(z.read(name).decode("utf-8-sig"))):
        assert int(r["valid_pixels"]) >= cfg["min_valid_pixels"]
        assert int(r["total_pixels"]) == cfg["total_pixels"]
        groups[r["reservoir_id"],r["lat"],r["lon"],r["area_m2"]].append(r)

def status(high, growth):
    return ("routine", "watch", "priority")[int(high) + int(growth)]

def sample(r):
    # classify uses age only for display. No historical availability is simulated.
    return dict(value=float(r["ndci"]), observed_at=r["observed_at"], age_hours=0)

threshold = D(str(cfg["ndci_increase"]))
rows = []
for (lake, lat, lon, area), records in groups.items():
    for a,b in pairwise(sorted(records, key=lambda r:r["observed_at"])):
        start,end = [datetime.fromisoformat(x["observed_at"]) for x in (a,b)]
        hours = D(str((end-start).total_seconds())) / 3600
        assert start.date() < end.date() and hours <= cfg["max_pair_gap_hours"]
        assert abs(hours-D(b["hours_since_previous"])) <= D("0.0005")
        delta = D(b["ndci"]) - D(a["ndci"])
        assert delta == D(b["delta_ndci"])
        rate = delta * 24 / hours
        base = classify([sample(b),sample(a)],cfg)[0]
        high = D(b["ndci"]) >= D(str(cfg["ndci_level"]))
        rise = delta >= threshold
        assert base == status(high,rise)
        row = dict(lake=lake, start=a["observed_at"], end=b["observed_at"],
                   days=round(hours/24,5), previous=a["ndci"], current=b["ndci"],
                   delta=delta, per_day=round(rate,7), high=int(high), rise=int(rise),
                   baseline=base)
        for days in (3,5,7,10):
            fast = rate >= threshold / days
            row[f"fast_{days}d"] = int(fast)
            row[f"speed_{days}d"] = status(high,fast)
            row[f"both_{days}d"] = status(high,rise and fast)
        rows.append(row)

assert len(rows)==47 and len(groups)==3
with (HERE/"pairs.csv").open("w",encoding="utf-8-sig",newline="") as f:
    writer=csv.DictWriter(f,fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
for lake in [None]+sorted({r["lake"] for r in rows}):
    subset=[r for r in rows if not lake or r["lake"]==lake]
    print(lake,len(subset),sum(r["rise"] for r in subset))
    for key in ("baseline","speed_5d","both_5d"):
        print(key,Counter(r[key] for r in subset))
for d in (3,5,7,10):
    print(d,sum(r[f"fast_{d}d"] for r in rows),sum(r[f"fast_{d}d"]*r["rise"] for r in rows))
for r in rows:
    if r["rise"] or r["fast_5d"]:
        print(*(r[k] for k in ("lake","end","days","delta","per_day","baseline","speed_5d","both_5d")))
