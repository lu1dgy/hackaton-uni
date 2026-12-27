"""Strict historical NDCI adapter; never invent or backdate observations."""
import csv
import json
import math
from datetime import datetime, timezone, timedelta
from pathlib import Path

LAT, LON = 32.82058, 35.58735
SITE = "kinneret-tal-a"
FIELDS = ("reservoir_id", "site_id", "lat", "lon", "observed_at", "available_at",
          "metric", "unit", "value", "valid_pixels", "total_pixels", "area_m2",
          "scene_id", "source")

def utc(value):
    t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("timezone required")
    return t.astimezone(timezone.utc)

def z(t):
    return t.isoformat().replace("+00:00", "Z")

def validate(r):
    if any(r.get(k) in (None, "") for k in FIELDS):
        raise ValueError("missing required satellite fields")
    if (r["reservoir_id"] != "kinneret" or r["site_id"] != SITE or
        abs(float(r["lat"])-LAT)>1e-8 or abs(float(r["lon"])-LON)>1e-8 or
        not all(math.isfinite(float(r[k])) for k in ("lat","lon"))):
        raise ValueError("wrong site or coordinates")
    if r["metric"] != "ndci" or str(r["unit"]) != "1":
        raise ValueError("wrong metric/unit")
    value = float(r["value"])
    vp,tp=float(r["valid_pixels"]),float(r["total_pixels"])
    if not -1 <= value <= 1 or tp != 25 or not 20 <= vp <= 25 or not vp.is_integer() or float(r["area_m2"]) != 10000:
        raise ValueError("invalid NDCI or pixel coverage")
    obs, avail = utc(r["observed_at"]), utc(r["available_at"])
    if avail < obs:
        raise ValueError("availability precedes capture")
    if not str(r["source"]).startswith("https://earth-search.aws.element84.com/") or not str(r["scene_id"]).startswith(("S2A_", "S2B_", "S2C_")):
        raise ValueError("not a documented Earth Search Sentinel-2 scene")
    out = {k:r[k] for k in FIELDS}
    out.update(lat=LAT,lon=LON,value=value,valid_pixels=int(vp),total_pixels=25,area_m2=10000,observed_at=z(obs),available_at=z(avail))
    return out

def load(paths):
    rows, rejected = [], []
    for path in map(Path,paths):
        if path.suffix == ".csv":
            with path.open(newline="",encoding="utf-8-sig") as f:
                raw = list(csv.DictReader(f))
        else:
            doc=json.loads(path.read_text(encoding="utf-8"))
            raw=[]
            for i,e in enumerate(doc if isinstance(doc,list) else [doc]):
                try:
                    req,w=e["request"],e["water"]
                    if any(x.get("mode")=="simulation" or x.get("simulation") for x in (e,req,w)):
                        raise ValueError("simulation")
                    if w.get("source_status")=="unavailable":
                        raise ValueError("unavailable source")
                    for o in w["observations"]:
                        if o.get("simulation") or o.get("mode")=="simulation":
                            raise ValueError("simulation")
                        if utc(o["available_at"])>utc(req["as_of"]):
                            raise ValueError("receipt after response as_of")
                        raw.append({**o,"reservoir_id":req["reservoir_id"],"site_id":SITE,
                                    "lat":req["lat"],"lon":req["lon"]})
                except (KeyError,TypeError,ValueError) as exc:
                    rejected.append({"file":path.name,"row":i+1,"reason":str(exc)})
        for i,r in enumerate(raw):
            try:
                if r.get("mode")=="simulation" or str(r.get("simulation","")).lower() in ("true","1","yes"):
                    raise ValueError("simulation")
                rows.append(validate(r))
            except (KeyError,TypeError,ValueError,OverflowError) as exc:
                rejected.append({"file":path.name,"row":i+1,"reason":str(exc)})
    unique={}
    for r in rows:
        key=r["scene_id"]
        old=unique.get(key)
        if old and any(old[k]!=r[k] for k in FIELDS if k!="available_at"):
            raise ValueError("conflicting duplicate scene: "+key)
        if not old or utc(r["available_at"])<utc(old["available_at"]):
            unique[key]=r
    return sorted(unique.values(),key=lambda r:(utc(r["observed_at"]),r["scene_id"])),rejected

def asof(rows, cutoff, max_age_days=21):
    eligible=[r for r in rows if utc(r["observed_at"])<cutoff and utc(r["available_at"])<=cutoff
              and cutoff-utc(r["observed_at"])<=timedelta(days=max_age_days)]
    return max(eligible,key=lambda r:(utc(r["observed_at"]),r["scene_id"]),default=None)
