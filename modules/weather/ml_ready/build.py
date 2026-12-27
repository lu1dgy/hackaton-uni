"""Build audited, versioned research tables from the merged history artifacts."""
import argparse
import csv
import gzip
import hashlib
import io
import json
import math
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from .satellite import load, asof, utc, FIELDS

ROOT=Path(__file__).resolve().parent.parent
KEY="Microcystis flos-aquae"
FIELDS_IOLR={KEY:"microcystis", "Nitrite":"nitrite","Ammonium":"ammonium","Oxygen":"oxygen",
             "Norg":"norg","Phosphate":"phosphate","Diatomaceae":"diatomaceae","Cryptophytes":"cryptophytes",
             "Prasinophyte":"prasinophyte","Haptophytes":"haptophytes","Temperature":"water_temperature"}
METRICS={"air_temp_c":"degC","wind_m_s":"m/s","precip_mm":"mm","shortwave_w_m2":"W/m2"}
HOURS=(24,72,168)
LAGS=(7,14,28)
PINNED={"iolr":"b92d0c30c9f834e14a945093489b4eb24f7ce0263f5d00207fcf73e3bd9572fc", "features":"c25f6adab41036e968ab93f3b7fd9e915cebd82bba051518a7464b87ab6b0d03", "labels":"f97e530a6955d7f9e94c2823cac1d5ed27bee05392aad96e6e0c8fe29963ca55"}
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def read(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        reader=csv.DictReader(f)
        if not reader.fieldnames or len(reader.fieldnames)!=len(set(reader.fieldnames)):
            raise ValueError("invalid header")
        rows=list(reader)
        if any(None in r or any(v is None for v in r.values()) for r in rows):
            raise ValueError("malformed CSV")
        return rows

def number(v):
    if v=="": return None
    n=float(v)
    if not math.isfinite(n): raise ValueError("nonfinite measurement")
    return n

def iolr(path):
    rows=read(path); out={}
    for r in rows:
        if set(r)!={"Date",*FIELDS_IOLR}: raise ValueError("unexpected IOLR schema")
        d=date.fromisoformat(r["Date"])
        if d in out: raise ValueError("duplicate IOLR date")
        nums={k:number(r[k]) for k in FIELDS_IOLR}
        for k,v in nums.items():
            if v is not None and k!="Temperature" and not 0<=v<=1:
                raise ValueError("normalized field outside 0..1")
        out[d]=nums
    dates=sorted(out)
    if any((b-a).days!=7 for a,b in zip(dates,dates[1:])): raise ValueError("not exact weekly calendar")
    return out

def stats(values):
    valid=[v for v in values if v is not None and v!=""]
    return {"n":len(values),"present":len(valid),"missing":len(values)-len(valid),
            "zero":sum(float(v)==0 for v in valid),"min":min(map(float,valid),default=None),
            "max":max(map(float,valid),default=None)}

def split(d,target):
    def period(t):
        return "train" if t.year<=2012 else "validation" if t.year<=2016 else "historical_test" if t.year<=2020 else "outside"
    return period(d) if period(d)==period(target) else "purged_boundary"

def water_features(data,d,delay):
    # Date-only sample, conservative upper bound next midnight + assumed delay.
    # t-7 may be ineligible under a 7 day delay: no silent look-ahead.
    out={}
    for k,name in FIELDS_IOLR.items():
        for lag in LAGS:
            event=d-timedelta(days=lag)
            v=data.get(event,{}).get(k) if lag>=delay+1 else None
            out[f"{name}_lag_{lag}d"]=v
        candidates=[(s,r[k]) for s,r in data.items() if 0<(d-s).days<=56 and (d-s).days>=delay+1 and r[k] is not None]
        last=max(candidates,default=None)
        out[f"{name}_last"]=last[1] if last else None
        out[f"{name}_age_days"]=(d-last[0]).days if last else None
    return out

def weather_columns():
    result={"season_sin":"1","season_cos":"1"}
    for h in HOURS:
        for m,u in METRICS.items():
            result[f"{m}_{h}h"]=u
            result[f"{m}_anomaly_{h}h"]=u
        for trig in ("sin","cos"): result[f"wind_from_{trig}_{h}h"]="1"
    return result

def write(path, rows, fields):
    # gzip with fixed header and newline for byte reproducibility.
    buf=io.StringIO(newline="")
    w=csv.DictWriter(buf,fieldnames=fields,lineterminator="\n")
    w.writeheader();w.writerows(rows)
    data=buf.getvalue().encode()
    if path.suffix==".gz":
        encoded=io.BytesIO()
        with gzip.GzipFile(filename="",fileobj=encoded,mode="wb",mtime=0) as gz: gz.write(data)
        data=encoded.getvalue()
    path.write_bytes(data)

def dump(path,obj):
    path.write_text(json.dumps(obj,indent=2,ensure_ascii=False,sort_keys=True)+"\n",encoding="utf-8")

def build(ip,fp,lp,out,satellite_paths=(),delay=7):
    if delay not in (0,7,14): raise ValueError("delay must be 0, 7 or 14 days")
    if sha(ip)!=PINNED["iolr"]: raise ValueError("original IOLR checksum mismatch")
    if sha(fp)!=PINNED["features"] or sha(lp)!=PINNED["labels"]: raise ValueError("upstream ERA5/label snapshot checksum mismatch; review new snapshot explicitly")
    data=iolr(ip)
    features=read(fp); labels=read(lp)
    dates=sorted(data); expected=[d.isoformat() for d in dates]
    if [r["event_date"] for r in features]!=expected or [r["event_date"] for r in labels]!=expected:
        raise ValueError("source calendars differ")
    weather=weather_columns()
    sat,rejected=load(satellite_paths)
    a=[]; water=[]; target=[]; sat_join=[]; folds=[]
    for d,f,l in zip(dates,features,labels):
        t=d+timedelta(days=7); value=data[d][KEY]; nxt=data.get(t,{}).get(KEY)
        delta=nxt-value if nxt is not None and value is not None else None
        if number(l["biomass_normalized"])!=value or number(l["next_week_biomass_normalized"])!=nxt:
            raise ValueError("source target disagreement")
        if (f["site_id"]!="kinneret-tal-a" or l["site_id"]!=f["site_id"] or
            f["cutoff_utc"]!=d.isoformat()+"T00:00:00Z" or f["source_type"]!="retrospective_reanalysis" or
            f["historical_availability_verified"]!="False"):
            raise ValueError("unexpected upstream provenance")
        cutoff=utc(f["cutoff_utc"])
        for h in HOURS:
            if utc(f[f"weather_retrieved_at_{h}h"])<=cutoff: raise ValueError("unexpected archive receipt")
            for m in METRICS:
                if number(f[f"{m}_anomaly_{h}h"]) is not None and int(f[f"{m}_prior_years_{h}h"])<3:
                    raise ValueError("invalid prior-year anomaly")
        key={"site_id":f["site_id"],"event_date":d.isoformat()}
        a.append({**key,**{k:number(f[k]) for k in weather}})
        water.append({**key,**water_features(data,d,delay)})
        target.append({**key,"cutoff_utc":f["cutoff_utc"],"target_date":t.isoformat(),
                       "split":split(d,t),"target_t7":nxt,"target_delta_t7":delta,
                       "current_biomass_label_only":value,"strict_operational_eligible":False})
        s=asof(sat,cutoff)
        sat_join.append({**key,"ndci":s["value"] if s else None,"ndci_age_days":(cutoff-utc(s["observed_at"])).total_seconds()/86400 if s else None,
                         "ndci_observed_at":s["observed_at"] if s else None,"ndci_available_at":s["available_at"] if s else None,
                         "ndci_scene_id":s["scene_id"] if s else None})
        for end in (2008,2010,2012):
            if t.year<=end: assignment="train"
            elif d.year>end and t.year<=end+2: assignment="validation"
            else: continue
            folds.append({**key,"fold":f"through_{end}","split":assignment})
    out.mkdir(parents=True,exist_ok=True)
    for name,rows in (("A_weather.csv.gz",a),("A_iolr_lags.csv.gz",water),("targets.csv",target),("B_satellite_asof.csv",sat_join),("rolling_folds.csv",folds)):
        write(out/name,rows,list(rows[0]))
    write(out/"C_ndci_observations.csv",sat,FIELDS)
    audit={k:stats([r[k] for r in data.values()]) for k in FIELDS_IOLR}
    for k,v in audit.items():
        run=longest=0
        for d in dates:
            run=run+1 if data[d][k] is None else 0
            longest=max(longest,run)
        v["longest_missing_run_weeks"]=longest
    per_year=[]
    for yr in sorted({d.year for d in dates}):
        for k in FIELDS_IOLR:
            per_year.append({"year":yr,"field":k,**stats([r[k] for d,r in data.items() if d.year==yr])})
    write(out/"iolr_coverage_by_year.csv",per_year,list(per_year[0]))
    per_month=[]
    for mo in range(1,13):
        for k in FIELDS_IOLR:
            per_month.append({"month":mo,"field":k,**stats([r[k] for d,r in data.items() if d.month==mo])})
    write(out/"iolr_coverage_by_month.csv",per_month,list(per_month[0]))
    split_counts={}
    for name in sorted({r["split"] for r in target}):
        subset=[r for r in target if r["split"]==name]
        split_counts[name]={"rows":len(subset),"target_t7":sum(r["target_t7"] is not None for r in subset),"target_delta_t7":sum(r["target_delta_t7"] is not None for r in subset)}
    profile={k:stats([r[k] for r in a]) for k in weather}
    lag_profile={k:stats([r[k] for r in water]) for k in water[0] if k not in ("site_id","event_date")}
    dictionary={"keys":{"site_id":"station A only","event_date":"date-only UTC midnight cutoff; join key, not predictor"},
                "A_weather":{k:{"unit":u,"role":"retrospective_feature","availability_verified":False} for k,u in weather.items()},
                "A_iolr_lags":{k:{"unit":"days" if k.endswith("_age_days") else "degC" if k.startswith("water_temperature") else "published_normalized_1","role":"experimental_feature_only","availability_verified":False} for k in lag_profile},
                "targets":{"cutoff_utc":"metadata","target_date":"exact t+7 calendar date","split":"partition only","target_t7":"published normalized M. flos-aquae at t+7; no imputation","target_delta_t7":"t+7 minus t; requires both labels","current_biomass_label_only":"label/diagnostic only, NEVER predictor","strict_operational_eligible":"false; metadata only"},
                "B_satellite_asof":{"ndci":"dimensionless retrospective join respecting actual receipt","ndci_age_days":"days since acquisition","ndci_observed_at":"provenance","ndci_available_at":"provenance","ndci_scene_id":"provenance"},
                "C_ndci_observations":{k:"source metadata" for k in FIELDS}}
    dump(out/"dictionary.json",dictionary)
    eligible_lags=[k for k,v in lag_profile.items() if v["present"]]
    dump(out/"feature_allowlists.json",{"weather_only":list(weather),"lagged_biology_experimental":[*weather,*[k for k in eligible_lags if k.startswith("microcystis_")]],"all_iolr_experimental":[*weather,*eligible_lags],"satellite_optional":[*weather,"ndci","ndci_age_days"]})
    quality={"inputs":{"iolr":sha(ip),"features":sha(fp),"labels":sha(lp),"satellite":{str(Path(p).name):sha(Path(p)) for p in satellite_paths}},
             "source_iolr_md5":hashlib.md5(ip.read_bytes()).hexdigest(),"pinned_iolr_match":sha(ip)==PINNED["iolr"],
             "rows":len(dates),"start":str(dates[0]),"end":str(dates[-1]),"date_spacing_days":7,
             "iolr":audit,"weather_feature_coverage":profile,"iolr_lag_coverage":lag_profile,
             "split_counts":split_counts,"strict_operational_rows":0,"assumed_iolr_delay_days_after_end_of_sample_date":delay,
             "normalization_risk":"published scale; fit period and raw observations unknown; retrospective only",
             "satellite":{"accepted_scenes":len(sat),"rejected":rejected,"matched_asof_rows":sum(r["ndci"] is not None for r in sat_join)},
             "outputs":{name:sha(out/name) for name in ("A_weather.csv.gz","A_iolr_lags.csv.gz","targets.csv","B_satellite_asof.csv","C_ndci_observations.csv","rolling_folds.csv","iolr_coverage_by_year.csv","iolr_coverage_by_month.csv","dictionary.json","feature_allowlists.json")}}
    dump(out/"quality.json",quality)
    return quality

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--iolr",type=Path,default=ROOT/"history/dataset_ecolevol.csv")
    p.add_argument("--features",type=Path,default=ROOT/"history_analysis/results/features.csv")
    p.add_argument("--labels",type=Path,default=ROOT/"history_analysis/results/labels.csv")
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--satellite",type=Path,action="append",default=[])
    p.add_argument("--iolr-delay-days",type=int,choices=(0,7,14),default=7)
    args=p.parse_args()
    q=build(args.iolr,args.features,args.labels,args.out,args.satellite,args.iolr_delay_days)
    print(json.dumps({k:q[k] for k in ("rows","split_counts","strict_operational_rows","satellite")},indent=2))
