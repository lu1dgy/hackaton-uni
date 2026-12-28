"""CLI for live requests, historical snapshots and explicit simulations."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from . import WeatherService, WeatherError
from .models import isoformat_z, utc_now, identity, parse_datetime, RequestValidationError
from .storage import JsonWeatherStorage


def _load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _select_snapshot(path, request, mode):
    items = _load(path)
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list):
        raise RequestValidationError("snapshot must be an envelope or list of envelopes")
    cutoff = parse_datetime(request["as_of"])
    candidates = []
    for item in items:
        if not isinstance(item, dict) or "request" not in item or "weather" not in item:
            continue
        if identity(item["request"]) != identity(request):
            continue
        w = item["weather"]
        if (w.get("mode") == "simulation") != (mode == "simulation"):
            continue
        stamp = parse_datetime(w.get("available_at"))
        if stamp <= cutoff:
            candidates.append((stamp, item))
    if not candidates:
        raise RequestValidationError("No matching snapshot available at as_of")
    return max(candidates, key=lambda x: x[0])[1]


def main():
    parser = argparse.ArgumentParser(description="AlgaDoc weather module")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--request", help="JSON request or request envelope")
    group.add_argument("--offline", metavar="RESERVOIR_ID", help="Legacy unique-ID snapshot lookup")
    parser.add_argument("--mode", choices=("auto", "live", "archive", "simulation"), default="auto")
    parser.add_argument("--now", action="store_true", help="Replace request as_of by current UTC for live mode")
    parser.add_argument("--snapshot", help="Explicit JSON envelope/list for archive or simulation")
    parser.add_argument("--storage", help="Override the AlgaDoc weather cache directory")
    parser.add_argument("--output")
    args = parser.parse_args()
    try:
        service = WeatherService(storage=JsonWeatherStorage(args.storage))
        if args.offline:
            if args.snapshot or args.now or args.mode != "auto":
                raise RequestValidationError("--offline cannot be combined with snapshot, now or mode")
            result = service.load_saved(args.offline)
        else:
            raw = _load(args.request)
            if not isinstance(raw, dict):
                raise RequestValidationError("request file must contain one JSON object")
            request = raw.get("request", raw)
            mode = args.mode
            if args.now:
                if mode not in ("auto", "live"):
                    raise RequestValidationError("--now is only for live mode")
                request = {**request, "as_of": isoformat_z(utc_now())}
                mode = "live"
            if args.snapshot and mode not in ("archive", "simulation"):
                raise RequestValidationError("--snapshot requires --mode archive or simulation")
            snapshot = _select_snapshot(args.snapshot, request, mode) if args.snapshot else None
            result = service.fetch_result(request, mode=mode, snapshot=snapshot)
        rendered = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2)
        if args.output:
            Path(args.output).write_text(rendered + "\n", encoding="utf-8")
        # Provider failures are contractual JSON outputs, not CLI crashes.
        print(rendered)
        return 0
    except (OSError, ValueError, TypeError, WeatherError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
