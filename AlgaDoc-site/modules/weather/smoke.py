"""Live acceptance run. No API key; needs outbound access to Open-Meteo."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
from .models import isoformat_z, utc_now, UNITS
from .providers.open_meteo import OpenMeteoProvider
from .service import WeatherService
from .storage import JsonWeatherStorage


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--requests", default=Path(__file__).resolve().parent / "examples" /
                   "weather_acceptance_requests.json")
    p.add_argument("--output", default="weather_live_results.json")
    p.add_argument("--timeout", type=float, default=15)
    args = p.parse_args()
    requests = json.loads(Path(args.requests).read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as temp:
        service = WeatherService(OpenMeteoProvider(timeout=args.timeout), JsonWeatherStorage(temp))
        def run(q):
            return service.fetch_result({**q, "as_of": isoformat_z(utc_now())}, mode="live")
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(run, requests))
    Path(args.output).write_text(json.dumps(results, ensure_ascii=False, allow_nan=False, indent=2)+"\n",encoding="utf-8")
    pass_count=0
    for result in results:
        q,w=result["request"],result["weather"]
        ok=w["mode"]=="live" and len(w["forecast"])==q["horizon_hours"] and all(
            set(UNITS)<=row.keys() and all(row[k] is not None for k in UNITS) for row in w["forecast"])
        pass_count+=ok
        print(f"{q['reservoir_id']}: {'PASS' if ok else 'FAIL'} {len(w['forecast'])}/{q['horizon_hours']} | {w['limitation']}")
    print(f"Live complete: {pass_count}/{len(results)}")
    return 0 if pass_count==len(results) else 1

if __name__ == "__main__":
    raise SystemExit(main())
