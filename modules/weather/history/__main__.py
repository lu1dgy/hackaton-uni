"""Independent CLI: download history and generate CSV windows without network."""
import argparse
import calendar
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from .core import (SITE, COLUMNS, FIELDS, METRICS, WINDOWS, UTC, fetch, merge, write_csv,
                   read_weather, read_iolr, index_rows, window, climatology, atomic, parse, stamp)


def acquire(start,end,output,cache,offline=False,workers=2):
    from concurrent.futures import ThreadPoolExecutor
    # Calendar years, first chunk includes the seven-day warmup.
    # Keep a stable 2020+warmup query for the explicit first stage.
    chunks=[]
    for year in range(start.year,end.year+1):
        lo=max(start,date(year,1,1))
        hi=min(end,date(year,12,31))
        if year==start.year: lo-=timedelta(days=7)
        chunks.append((lo,hi))
    def get(chunk):
        rows,meta=fetch(*chunk,cache,offline=offline)
        print(f"{chunk[0]}..{chunk[1]}: {meta['received_hours']}/{meta['expected_hours']}",flush=True)
        return rows,meta
    with ThreadPoolExecutor(max_workers=workers) as pool:
        parts=list(pool.map(get,chunks))
    rows=merge(*(p[0] for p in parts))
    meta=[p[1] for p in parts]
    output.mkdir(parents=True,exist_ok=True)
    write_csv(output/"AlgaDoc-weather.csv",rows,COLUMNS)
    target=[r for r in rows if start.isoformat()<=r["time_utc"][:10]<=end.isoformat()]
    expected=(end-start).days*24+24
    summary={"source_type":"reanalysis","site":SITE,"start":str(start),"end":str(end),
             "expected_hours":expected,"positions":len(target),"warmup_hours":len(rows)-len(target),
             "missing_by_field":{f:sum(r[f] is None for r in target) for f in FIELDS.values()},
             "missing_all_fields":sum(all(r[f] is None for f in FIELDS.values()) for r in target),
             "duplicates":len(rows)-len({r["time_utc"] for r in rows}),"requests":meta}
    atomic(output/"AlgaDoc-weather-manifest.json",json.dumps(summary,ensure_ascii=False,indent=2).encode())
    if len(target)!=expected: raise ValueError("Unexpected hour positions")
    return summary


def make_windows(weather,iolr,output,*,start,end,comparison_start=None,events_file=None):
    idx=index_rows(read_weather(weather))
    events=read_iolr(iolr,start=start,end=end)
    if events_file:
        # Snapshot observations: request explicit UTC timestamp; floor to completed-hour
        # boundary. Dedup exact observed_at, retain source distinction.
        provided=json.loads(Path(events_file).read_text())
        seen=set()
        for row in provided:
            t=parse(row["observed_at"])
            if row.get("site_id")!=SITE["site_id"]: raise ValueError("Wrong snapshot site")
            if t in seen: continue
            seen.add(t)
            if start<=t.date()<=end:
                events.append({"event":stamp(t),"cutoff":t,"event_source":"sentinel"})
    rows=[]; climate_cache={}; monthly_cache={}
    for event in events:
        for hrs in WINDOWS:
            r=window(idx,event,hrs)
            if comparison_start is not None:
                key=(event["cutoff"].year,event["cutoff"].month,event["cutoff"].hour,hrs)
                if key not in climate_cache:
                    climate_cache[key]=climatology(idx,event,hrs,comparison_start,monthly_cache)
                r.update(climate_cache[key])
                for metric in METRICS.values():
                    baseline=r.get(metric+"_prior_month_median")
                    if metric!="mean_wind_from_deg":
                        r[metric+"_deviation"]=round(r[metric]-baseline,6) if baseline is not None and r[metric] is not None else None
            rows.append(r)
    if not rows: raise ValueError("No events")
    output.mkdir(parents=True,exist_ok=True)
    write_csv(output/"AlgaDoc-weather-windows.csv",rows,list(rows[0]))
    iolr_events=[e for e in events if e["event_source"]=="IOLR"]
    report={"iolr_dates":len(iolr_events),"biomass_dates":sum(e["biomass_normalized"] is not None for e in iolr_events),
            "windows":len(rows),"incomplete_windows":sum(r["quality"]!="complete" for r in rows),
            "undefined_wind_windows":sum(r["mean_wind_from_deg"] is None for r in rows),
            "missing_hours_by_field":{f:sum(r["window_hours"]-r[f+"_filled_hours"] for r in rows) for f in FIELDS.values()}}
    atomic(output/"AlgaDoc-weather-windows-summary.json",json.dumps(report,indent=2).encode())
    print(json.dumps(report,indent=2))
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    a=sub.add_parser("download")
    a.add_argument("--start",type=date.fromisoformat,required=True); a.add_argument("--end",type=date.fromisoformat,required=True)
    a.add_argument("--out",type=Path,required=True); a.add_argument("--cache",type=Path,required=True)
    a.add_argument("--offline",action="store_true"); a.add_argument("--workers",type=int,choices=[1,2,3],default=2)
    w=sub.add_parser("windows")
    w.add_argument("--weather",type=Path,required=True); w.add_argument("--iolr",type=Path,default=Path(__file__).with_name("dataset_ecolevol.csv"))
    w.add_argument("--start",type=date.fromisoformat,default=date(2018,1,1)); w.add_argument("--end",type=date.fromisoformat,default=date(2020,12,31))
    w.add_argument("--out",type=Path,required=True); w.add_argument("--comparison-start",type=int)
    w.add_argument("--events",type=Path)
    args=p.parse_args()
    if args.end<args.start: p.error("End before start")
    if args.command=="download":
        s=acquire(args.start,args.end,args.out,args.cache,args.offline,args.workers)
        print({k:v for k,v in s.items() if k!="requests"})
    else:
        make_windows(args.weather,args.iolr,args.out,start=args.start,end=args.end,comparison_start=args.comparison_start,events_file=args.events)


if __name__=="__main__": main()
