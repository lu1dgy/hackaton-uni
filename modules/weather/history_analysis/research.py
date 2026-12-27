"""Reproducible exploratory associations on actual ERA5/IOLR, never trains a predictor."""
from __future__ import annotations
import argparse
import csv
import gzip
import hashlib
import json
import math
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from scipy.stats import rankdata
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .analysis import Archive, historical_context, utc
from ..history.core import read_iolr, SITE, METRICS, WINDOWS, write_csv
from ..history.window_math import SCALARS

SEED=20261227
BOOT=1000
MIN_PRIOR=3
BASE=Path(__file__).resolve().parents[1]/"history"
DEFAULT_CANON=BASE/"data"/"extended-all"/"AlgaDoc-weather-windows.csv.gz"


def read_table(path):
    with (gzip.open if str(path).endswith(".gz") else open)(path,"rt",encoding="utf-8-sig",newline="") as stream:
        return list(csv.DictReader(stream))


def compare_to_canonical(contexts,canonical):
    rows={(r["event"],int(r["window_hours"])):r for r in canonical}
    max_delta=0.0; comparisons=0
    for event,context in contexts:
        for w in context["windows"]:
            r=rows.pop((event["event"],w["window_hours"]))
            for f,metric in METRICS.items():
                expected=float(r[metric]) if r[metric] else None
                value=w["summary"][f]
                if expected is None or value is None:
                    if expected is not None or value is not None: raise ValueError("Missingness mismatch")
                else:
                    delta=abs(value-expected)
                    if delta>5.1e-7: raise ValueError(f"Canonical mismatch {event['event']} {metric} {delta}")
                    max_delta=max(max_delta,delta)
                if int(r[f+"_filled_hours"])!=w["present_by_field"][f]:
                    raise ValueError("Canonical coverage mismatch")
                comparisons+=1
                if f in SCALARS:
                    ref=w["seasonal_reference"][f]
                    expected=float(r[metric+"_prior_month_median"]) if r[metric+"_prior_month_median"] else None
                    if expected!=ref["reference_median"] or int(r[metric+"_prior_years"])!=ref["comparison_years"]:
                        raise ValueError(f"Canonical baseline mismatch {event['event']} {metric}")
                    comparisons+=1
    if rows: raise ValueError("Unmatched canonical events")
    return {"windows":sum(len(c["windows"]) for _,c in contexts),"metric_and_reference_checks":comparisons,
            "max_abs_unrounded_vs_csv":max_delta}


def build_tables(events,archive):
    """One feature row per observed date. Future/target values only in separate labels."""
    contexts=[]; features=[]; labels=[]
    lookup={date.fromisoformat(e["event"]):e["biomass_normalized"] for e in events}
    for e in events:
        d=date.fromisoformat(e["event"]); t=e["biomass_normalized"]
        c=historical_context(archive,e["event"])
        contexts.append((e,c))
        row={"site_id":SITE["site_id"],"event_date":e["event"],"cutoff_utc":c["windows"][0]["window_end_exclusive"],
             "year":d.year,"month":d.month,
             "season_sin":math.sin(2*math.pi*(d.timetuple().tm_yday-1)/(366 if date(d.year,12,31).timetuple().tm_yday==366 else 365)),
             "season_cos":math.cos(2*math.pi*(d.timetuple().tm_yday-1)/(366 if date(d.year,12,31).timetuple().tm_yday==366 else 365)),
             "source_type":"retrospective_reanalysis",
             "historical_availability_verified":False}
        for w in c["windows"]:
            suffix=f"_{w['window_hours']}h"
            for f in SCALARS:
                row[f+suffix]=w["summary"][f]
                ref=w["seasonal_reference"][f]
                row[f+"_prior_years"+suffix]=ref["comparison_years"]
                row[f+"_anomaly"+suffix]=ref["difference"] if ref["comparison_years"]>=MIN_PRIOR else None
            direction=w["summary"]["wind_from_deg"]
            for name,fn in (("wind_from_sin",math.sin),("wind_from_cos",math.cos)):
                row[name+suffix]=fn(math.radians(direction)) if direction is not None else None
            for f,n in w["present_by_field"].items(): row[f+"_filled_hours"+suffix]=n
            row["weather_retrieved_at"+suffix]=w["retrieved_at_latest"]
        features.append(row)
        before=lookup.get(d-timedelta(days=7)); after=lookup.get(d+timedelta(days=7))
        labels.append({"site_id":SITE["site_id"],"event_date":e["event"],"biomass_normalized":t,
                       "exact_previous_week_date":str(d-timedelta(days=7)) if d-timedelta(days=7) in lookup else None,
                       "delta_from_previous_week":t-before if t is not None and before is not None else None,
                       "exact_next_week_date":str(d+timedelta(days=7)) if d+timedelta(days=7) in lookup else None,
                       "next_week_biomass_normalized":after,
                       "delta_to_next_week":after-t if t is not None and after is not None else None})
    return features,labels,contexts


def pearson(x,y):
    x=x-np.mean(x); y=y-np.mean(y)
    denom=np.linalg.norm(x)*np.linalg.norm(y)
    return float(x@y/denom) if denom>1e-14 else None


def residual_rank(x,year,month,baseline=None):
    """Additive calendar month and calendar year fixed effects, descriptive only."""
    design=np.column_stack([np.ones(len(x)), *[(year==v).astype(float) for v in np.unique(year)[1:]],
                            *[(month==v).astype(float) for v in np.unique(month)[1:]]])
    if baseline is not None:
        design=np.column_stack([design,rankdata(baseline)])
    rank=rankdata(x)
    return rank-design@np.linalg.lstsq(design,rank,rcond=None)[0]


def grouped_interval(x,y,years,*,seed=SEED,n_boot=BOOT):
    """Fixed-rank residual year-cluster bootstrap; no independent-week assumption."""
    unique=np.unique(years)
    grouped=[]
    for yr in unique:
        a=x[years==yr];b=y[years==yr]
        grouped.append([len(a),a.sum(),b.sum(),a@a,b@b,a@b])
    g=np.asarray(grouped)
    if len(g)<5:return None,None,None,None
    rng=np.random.default_rng(seed)
    def correlations(s):
        n,sx,sy,sxx,syy,sxy=s.T
        den=np.sqrt(np.maximum(sxx-sx*sx/n,0)*np.maximum(syy-sy*sy/n,0))
        return np.divide(sxy-sx*sy/n,den,out=np.full(len(s),np.nan),where=den>1e-14)
    draws=rng.integers(0,len(g),size=(n_boot,len(g)))
    v=correlations(g[draws].sum(axis=1))
    # Adjacent two-year blocks as sensitivity; retain within-years and adjacent year dependence.
    starts=np.flatnonzero(np.diff(unique)==1)
    if len(starts):
        blocks=rng.choice(starts,size=(n_boot,math.ceil(len(g)/2)))
        ids=np.stack([blocks,blocks+1],axis=-1).reshape(n_boot,-1)[:,:len(g)]
        two=correlations(g[ids].sum(axis=1))
    else:two=np.array([np.nan])
    def bounds(a):
        a=a[np.isfinite(a)]
        return tuple(float(z) for z in np.quantile(a,[.025,.975])) if len(a) else (None,None)
    return (*bounds(v),*bounds(two))


def associations(features,labels):
    targets=("biomass_normalized","delta_from_previous_week","next_week_biomass_normalized","delta_to_next_week")
    candidates=[f"{f}_{h}h" for h in WINDOWS for f in (*SCALARS,"wind_from_sin","wind_from_cos")]
    candidates += [f"{f}_anomaly_{h}h" for h in WINDOWS for f in SCALARS]
    result=[]
    for target in targets:
        for predictor in candidates:
            valid=[i for i,(f,l) in enumerate(zip(features,labels)) if f[predictor] is not None and l[target] is not None]
            x=np.array([features[i][predictor] for i in valid]); y=np.array([labels[i][target] for i in valid])
            yr=np.array([features[i]["year"] for i in valid]);mo=np.array([features[i]["month"] for i in valid])
            raw=pearson(rankdata(x),rankdata(y)) if len(x)>2 else None
            adj=None;ci=(None,)*4;loo_min=loo_max=None
            if len(x)>40 and len(np.unique(yr))>=5:
                rx=residual_rank(x,yr,mo);ry=residual_rank(y,yr,mo)
                adj=pearson(rx,ry)
                if adj is not None:
                    ci=grouped_interval(rx,ry,yr)
                    leave=[pearson(rx[yr!=year],ry[yr!=year]) for year in np.unique(yr)]
                    leave=[v for v in leave if v is not None]
                    if leave:loo_min,loo_max=min(leave),max(leave)
            result.append({"target":target,"feature":predictor,"n":len(valid),"years":len(np.unique(yr)),
                           "spearman_raw":raw,"spearman_month_year_adjusted":adj,
                           "year_boot_low":ci[0],"year_boot_high":ci[1],"two_year_boot_low":ci[2],
                           "two_year_boot_high":ci[3],"leave_year_out_min":loo_min,"leave_year_out_max":loo_max})
    return result


def conditional_next_week(features,labels,results):
    """Sensitivity on paired weeks; partial rank correlation controlling observed biomass."""
    candidates=list(dict.fromkeys(r["feature"] for r in results))
    rows=[]
    for target in ("next_week_biomass_normalized","delta_to_next_week"):
        for predictor in candidates:
            valid=[i for i,(f,l) in enumerate(zip(features,labels)) if f[predictor] is not None
                   and l[target] is not None and l["biomass_normalized"] is not None]
            x=np.array([features[i][predictor] for i in valid])
            y=np.array([labels[i][target] for i in valid])
            baseline=np.array([labels[i]["biomass_normalized"] for i in valid])
            yr=np.array([features[i]["year"] for i in valid]);mo=np.array([features[i]["month"] for i in valid])
            raw=pearson(residual_rank(x,yr,mo),residual_rank(y,yr,mo))
            rx=residual_rank(x,yr,mo,baseline);ry=residual_rank(y,yr,mo,baseline)
            adjusted=pearson(rx,ry)
            ci=grouped_interval(rx,ry,yr) if adjusted is not None else (None,)*4
            rows.append({"target":target,"feature":predictor,"n":len(valid),
                         "month_year_adjusted_same_rows":raw,"also_current_biomass_adjusted":adjusted,
                         "year_boot_low":ci[0],"year_boot_high":ci[1],
                         "two_year_boot_low":ci[2],"two_year_boot_high":ci[3]})
    return rows


def plot(out,features,labels,results):
    dates=[date.fromisoformat(f["event_date"]) for f in features]
    biomass=np.array([l["biomass_normalized"] if l["biomass_normalized"] is not None else np.nan for l in labels])
    fig,ax=plt.subplots(2,1,figsize=(11,6),sharex=True,layout="constrained")
    ax[0].scatter(dates,biomass,s=9,alpha=.62,color="#147c7e")
    ax[0].set_ylabel("Normalized biomass (IOLR)");ax[0].set_title("Kinneret station A · observed biomass and missingness",loc="left")
    years=sorted(set(d.year for d in dates))
    counts=[sum(d.year==y and np.isfinite(v) for d,v in zip(dates,biomass)) for y in years]
    totals=[sum(d.year==y for d in dates) for y in years]
    ax[1].bar([date(y,7,1) for y in years],np.array(counts)/totals*100,width=300,color="#307aaf")
    ax[1].set(ylabel="Observed weeks (%)",ylim=(0,100));ax[1].grid(axis="y",alpha=.2)
    fig.savefig(out/"biomass_coverage.png",dpi=140);plt.close(fig)

    # Explicit full grid, not just statistically convenient winners.
    subset=[r for r in results if r["target"]=="biomass_normalized"]
    feat=[r["feature"] for r in subset]
    raw=np.array([r["spearman_raw"] for r in subset],float)
    adj=np.array([r["spearman_month_year_adjusted"] for r in subset],float)
    fig,ax=plt.subplots(figsize=(9,11),layout="constrained")
    pos=np.arange(len(feat))
    ax.scatter(raw,pos,label="Raw Spearman",marker="o",color="#999999",s=25)
    ax.scatter(adj,pos,label="Month/year adjusted",color="#147c7e",s=25)
    lo=np.array([r["year_boot_low"] for r in subset],float);hi=np.array([r["year_boot_high"] for r in subset],float)
    for i in range(len(feat)):
        ax.plot([lo[i],hi[i]],[i,i],color="#147c7e",alpha=.4,lw=1.2)
    ax.axvline(0,color="#444",lw=1);ax.set(yticks=pos,yticklabels=feat,xlim=(-1,1),xlabel="Rank association (descriptive)")
    ax.invert_yaxis();ax.legend(loc="lower right");ax.grid(axis="x",alpha=.2)
    ax.set_title("Observed biomass · raw vs season/year adjusted\nIntervals: fixed-rank year-cluster bootstrap, not corrected for multiplicity",loc="left",fontsize=11)
    fig.savefig(out/"biomass_associations.png",dpi=140);plt.close(fig)

    # All adjusted associations, same scale across endpoints.
    targets=list(dict.fromkeys(r["target"] for r in results))
    matrix=np.array([[next(r["spearman_month_year_adjusted"] for r in results if r["target"]==t and r["feature"]==f) for t in targets] for f in feat],float)
    fig,ax=plt.subplots(figsize=(9,11),layout="constrained")
    im=ax.imshow(matrix,vmin=-.5,vmax=.5,cmap="RdBu_r",aspect="auto")
    ax.set(yticks=np.arange(len(feat)),yticklabels=feat,xticks=np.arange(len(targets)),
           xticklabels=["Observed level","7-day change","Next-week level","Next-week change"])
    ax.tick_params(axis="x",labelrotation=20)
    fig.colorbar(im,ax=ax,label="Adjusted rank association (clipped at ±0.5)")
    ax.set_title("Exploratory screening · no predictive model",loc="left")
    fig.savefig(out/"adjusted_associations.png",dpi=140);plt.close(fig)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("weather",type=Path);p.add_argument("--iolr",type=Path,default=BASE/"dataset_ecolevol.csv")
    p.add_argument("--canonical",type=Path,default=DEFAULT_CANON);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    archive=Archive.read(a.weather,reservoir_id=SITE["reservoir_id"],site_id=SITE["site_id"])
    events=read_iolr(a.iolr,start=date(2000,1,1),end=date(2020,12,31))
    features,labels,contexts=build_tables(events,archive)
    comparison=compare_to_canonical(contexts,read_table(a.canonical))
    results=associations(features,labels)
    write_csv(a.out/"features.csv",features,list(features[0]))
    write_csv(a.out/"labels.csv",labels,list(labels[0]))
    write_csv(a.out/"associations.csv",results,list(results[0]))
    conditional=conditional_next_week(features,labels,results)
    write_csv(a.out/"conditional_next_week.csv",conditional,list(conditional[0]))
    missing=[]
    for year in range(2000,2021):
        for month in range(1,13):
            items=[l for f,l in zip(features,labels) if f["year"]==year and f["month"]==month]
            missing.append({"year":year,"month":month,"scheduled":len(items),
                            "observed":sum(l["biomass_normalized"] is not None for l in items)})
    write_csv(a.out/"coverage_by_month_year.csv",missing,list(missing[0]))
    pairs=[(l["biomass_normalized"],l["next_week_biomass_normalized"]) for l in labels
           if l["biomass_normalized"] is not None and l["next_week_biomass_normalized"] is not None]
    summary={"source":"ERA5 retrospective reanalysis + normalized IOLR biomass","site":SITE,
             "input_csv_sha256":hashlib.sha256(a.weather.read_bytes()).hexdigest(),
             "iolr_sha256":hashlib.sha256(a.iolr.read_bytes()).hexdigest(),
             "canonical_sha256":hashlib.sha256(a.canonical.read_bytes()).hexdigest(),
             "scheduled_dates":len(events),"weather_positions_with_warmup":len(archive.rows),
             "labels":{f:sum(l[f] is not None for l in labels) for f in ("biomass_normalized","delta_from_previous_week","next_week_biomass_normalized","delta_to_next_week")},
             "exact_week_pair_spearman":pearson(rankdata([a for a,_ in pairs]),rankdata([b for _,b in pairs])),
             "comparison":comparison,"association_rows":len(results),"current_biomass_sensitivity_rows":len(conditional),"minimum_prior_years_for_anomaly":MIN_PRIOR,
             "bootstrap_seed":SEED,"bootstrap_replicates":BOOT,
             "weather_complete_windows":sum(all(v!="missing" for v in w["status_by_field"].values()) for _,c in contexts for w in c["windows"]),
             "versions":{"numpy":np.__version__,"matplotlib":matplotlib.__version__,"scipy":__import__("scipy").__version__},
             "limitations":["Historical availability of ERA5 and IOLR labels not verified","No imputed target or future weather","Descriptive associations only; no causal inference, no model training or out-of-sample performance"]}
    (a.out/"summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False,allow_nan=False)+"\n")
    plot(a.out,features,labels,results)
    print(json.dumps(summary,indent=2,ensure_ascii=False))

if __name__=="__main__":main()
