"""ERA5 ingestion, strict historical windows and prior-year climatology."""
import csv
import gzip
import hashlib
import json
import math
import statistics
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

UTC = timezone.utc
HOUR = timedelta(hours=1)
SITE = {"reservoir_id": "kinneret", "site_id": "kinneret-tal-a", "lat": 32.82058, "lon": 35.58735}
MODEL = "era5"
API = "https://archive-api.open-meteo.com/v1/archive"
IOLR_MD5 = "21cdeb2d2be850513bd78cbf26b13f13"
FIELDS = {"temperature_2m": "air_temp_c", "wind_speed_10m": "wind_m_s",
          "wind_direction_10m": "wind_from_deg", "precipitation": "precip_mm",
          "shortwave_radiation": "shortwave_w_m2"}
UNITS = dict(zip(FIELDS, ("°C", "m/s", "°", "mm", "W/m²")))
COLUMNS = [*SITE, "time_utc", *FIELDS.values(), "cell_lat", "cell_lon", "model", "retrieved_at"]
METRICS = {"air_temp_c": "mean_air_temp_c", "wind_m_s": "mean_wind_m_s",
           "wind_from_deg": "mean_wind_from_deg", "precip_mm": "sum_precip_mm",
           "shortwave_w_m2": "mean_shortwave_w_m2"}
WINDOWS = (24, 72, 168)
CALM = 1e-9


def stamp(t):
    return t.astimezone(UTC).isoformat().replace("+00:00", "Z")


def parse(t):
    value = datetime.fromisoformat(t.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("UTC offset required")
    return value.astimezone(UTC)


def midnight(d):
    return datetime.combine(d, datetime.min.time(), UTC)


def positions(start, end):
    """Inclusive calendar dates, UTC."""
    for h in range((end - start).days * 24 + 24):
        yield midnight(start) + h * HOUR


def request_url(start, end):
    if end < start:
        raise ValueError("end before start")
    return API + "?" + urlencode({"latitude": SITE["lat"], "longitude": SITE["lon"],
        "start_date": start.isoformat(), "end_date": end.isoformat(), "hourly": ",".join(FIELDS),
        "wind_speed_unit": "ms", "temperature_unit": "celsius", "precipitation_unit": "mm",
        "cell_selection": "nearest", "timezone": "GMT", "models": MODEL})


def number(v):
    if type(v) in (float, int) and math.isfinite(v):
        return v
    return None


def normalize(payload, start, end, retrieved_at):
    """Represent absent timestamps as missing rows, never invent values."""
    parse(retrieved_at)
    if payload.get("error") or payload.get("utc_offset_seconds") != 0:
        raise ValueError("Invalid ERA5 response or timezone")
    cell_lat, cell_lon = number(payload.get("latitude")), number(payload.get("longitude"))
    if cell_lat is None or cell_lon is None or abs(cell_lat)>90 or abs(cell_lon)>180:
        raise ValueError("Missing/invalid grid cell")
    hourly = payload["hourly"]
    times = hourly["time"]
    for key, unit in UNITS.items():
        if payload["hourly_units"].get(key) != unit:
            raise ValueError(f"Unexpected units {key}")
        if not isinstance(hourly.get(key), list) or len(hourly[key]) != len(times):
            raise ValueError(f"Inconsistent array {key}")
    indexed = {}
    lo, hi = midnight(start), midnight(end)+timedelta(days=1)
    for i,t in enumerate(times):
        t = parse(t + "Z" if len(t)==16 else t)
        if t != t.replace(minute=0, second=0, microsecond=0) or not lo<=t<hi or t in indexed:
            raise ValueError("Duplicate or off-grid provider time")
        indexed[t] = i
    rows = []
    for t in positions(start,end):
        i = indexed.get(t)
        vals = {out: number(hourly[key][i]) if i is not None else None for key,out in FIELDS.items()}
        for k in ("wind_m_s","precip_mm","shortwave_w_m2"):
            if vals[k] is not None and vals[k]<0:
                raise ValueError(f"Negative {k}")
        direction=vals["wind_from_deg"]
        if direction is not None and not 0<=direction<=360:
            raise ValueError("Invalid wind bearing")
        rows.append({**SITE,"time_utc":stamp(t),**vals,"cell_lat":cell_lat,"cell_lon":cell_lon,
                     "model":MODEL,"retrieved_at":retrieved_at})
    return rows, len(indexed)


def atomic(path, data):
    path=Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        tmp=Path(f.name)
        try:
            f.write(data)
            f.flush()
        except BaseException:
            tmp.unlink(missing_ok=True); raise
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def fetch(start,end,cache, *, opener=urlopen, clock=lambda:datetime.now(UTC), offline=False):
    """Cache exact query + raw response + receipt; offline never touches network."""
    url=request_url(start,end)
    path=Path(cache)/f"{start}_{end}.json.gz"
    if path.exists():
        record=json.loads(gzip.decompress(path.read_bytes()))
        if record["url"]!=url:
            raise ValueError("Cache query mismatch")
        if hashlib.sha256(json.dumps(record["payload"],sort_keys=True,separators=(",",":")).encode()).hexdigest()!=record["payload_sha256"]:
            raise ValueError("Cache payload checksum mismatch")
    else:
        if offline:
            raise FileNotFoundError(f"Offline cache miss: {path}")
        with opener(url,timeout=90) as response:
            payload=json.load(response)
        record={"url":url,"retrieved_at":stamp(clock()),"source_type":"reanalysis","payload":payload,
                "payload_sha256":hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":")).encode()).hexdigest()}
        normalize(payload,start,end,record["retrieved_at"])
        atomic(path,gzip.compress(json.dumps(record,ensure_ascii=False,separators=(",",":")).encode(),mtime=0))
    rows, received=normalize(record["payload"],start,end,record["retrieved_at"])
    meta={k:v for k,v in record.items() if k!="payload"}
    meta.update({"start":str(start),"end":str(end),"expected_hours":len(rows),"received_hours":received,
                 "cell_lat":rows[0]["cell_lat"],"cell_lon":rows[0]["cell_lon"]})
    return rows,meta


def merge(*groups):
    result={}
    for group in groups:
        for r in group:
            key=(r["reservoir_id"],r["site_id"],float(r["lat"]),float(r["lon"]),r["model"],r["time_utc"])
            old=result.get(key)
            if old is None or parse(r["retrieved_at"])>parse(old["retrieved_at"]):
                result[key]=r
            elif parse(r["retrieved_at"])==parse(old["retrieved_at"]) and r!=old:
                raise ValueError("Conflicting duplicate at same retrieval time")
    return sorted(result.values(),key=lambda r:(r["site_id"],r["time_utc"]))


def write_csv(path,rows,columns):
    import io
    out=io.StringIO(newline="")
    writer=csv.DictWriter(out,fieldnames=columns,lineterminator="\n")
    writer.writeheader(); writer.writerows(rows)
    atomic(path,out.getvalue().encode("utf-8"))


def read_weather(path):
    opener=gzip.open if str(path).endswith(".gz") else open
    with opener(path,mode="rt",encoding="utf-8",newline="") as f:
        result=[]
        for r in csv.DictReader(f):
            for k in ("lat","lon","cell_lat","cell_lon",*FIELDS.values()):
                r[k]=float(r[k]) if r[k]!="" else None
            if any(r[k]!=v for k,v in SITE.items()) or r["model"]!=MODEL:
                raise ValueError("Unexpected site or model in hourly CSV")
            t=parse(r["time_utc"])
            if t!=t.replace(minute=0,second=0,microsecond=0):
                raise ValueError("Non-hourly CSV position")
            r["time_utc"]=stamp(t)
            result.append(r)
    if len(merge(result))!=len(result):
        raise ValueError("Duplicate CSV time")
    return result


def read_iolr(path, *, verify=True, start=date(2018,1,1), end=date(2020,12,31)):
    if verify and hashlib.md5(Path(path).read_bytes()).hexdigest()!=IOLR_MD5:
        raise ValueError("IOLR original MD5 mismatch")
    with open(path,encoding="utf-8-sig",newline="") as f:
        seen=set(); events=[]
        for r in csv.DictReader(f):
            d=date.fromisoformat(r["Date"])
            if not start<=d<=end: continue
            if d in seen: raise ValueError("Duplicate IOLR event date")
            seen.add(d)
            raw=r["Microcystis flos-aquae"].strip()
            val=float(raw) if raw else None
            if val is not None and not math.isfinite(val): raise ValueError("Non-finite biomass")
            events.append({"event":str(d),"cutoff":midnight(d),"biomass_normalized":val,"event_source":"IOLR"})
    return sorted(events,key=lambda e:e["cutoff"])


def index_rows(rows):
    result={}
    for r in rows:
        if any(r[k]!=v for k,v in SITE.items()) or r["model"]!=MODEL:
            raise ValueError("Wrong weather site/model")
        t=parse(r["time_utc"])
        if t in result: raise ValueError("Duplicate hour")
        result[t]=r
    return result


def window(index,event,hours):
    if hours not in WINDOWS: raise ValueError("Invalid window")
    cutoff=event["cutoff"].astimezone(UTC).replace(minute=0,second=0,microsecond=0)
    start=cutoff-hours*HOUR
    rows=[index.get(start+i*HOUR,{}) for i in range(hours)]
    result={"site_id":SITE["site_id"],"event":event["event"],"event_source":event["event_source"],
            "cutoff_utc":stamp(cutoff),"window_start_utc":stamp(start),"window_hours":hours,
            "biomass_normalized":event.get("biomass_normalized")}
    from .window_math import aggregate
    agg=aggregate(rows,hours)
    for field,metric in METRICS.items():
        result[field+"_filled_hours"]=agg["present_by_field"][field]
        if field=="wind_from_deg":
            result["wind_vector_hours"]=agg["moving_vector_hours"]
        value=agg["summary"][field]
        result[metric]=round(value,6) if value is not None else None
    status=agg["status_by_field"]
    result["quality"]="incomplete" if "missing" in status.values() else "complete"
    result["direction_quality"]="missing" if status["wind_from_deg"]=="missing" else (
        "undefined_or_missing" if status["wind_from_deg"]=="undefined_resultant" else "defined")
    return result


def climatology(index,event,hours,years_start,monthly_cache=None):
    """Canonical shared seasonal reference, with strict complete-month policy."""
    from .window_math import prior_reference
    cutoff=event["cutoff"].astimezone(UTC).replace(minute=0,second=0,microsecond=0)
    def get_window(end,h):
        w=window(index,{"event":str(end),"event_source":"climatology","cutoff":end},h)
        return {field:w[metric] for field,metric in METRICS.items()}
    reference=prior_reference(get_window,cutoff,hours,years_start,{} if monthly_cache is None else monthly_cache)
    result={}
    for field,r in reference.items():
        metric=METRICS[field]
        result[metric+"_prior_years"]=r["comparison_years"]
        result[metric+"_prior_month_median"]=r["reference_median"]
    return result
