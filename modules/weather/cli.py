"""CLI: fetch live weather or print a previously saved result."""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path
from . import WeatherService, WeatherError
from .storage import JsonWeatherStorage, WeatherStorageError

def main() -> int:
    parser = argparse.ArgumentParser(description="Freshwater early-warning weather module")
    parser.add_argument("--request", help="Path to JSON file containing the request object")
    parser.add_argument("--offline", metavar="RESERVOIR_ID", help="Read latest saved result without network")
    parser.add_argument("--storage", default="data/weather", help="Directory for saved JSON results")
    parser.add_argument("--output", help="Optional path to write the result JSON")
    args = parser.parse_args()
    storage = JsonWeatherStorage(args.storage)
    try:
        if args.offline:
            result = storage.load(args.offline)
        elif args.request:
            request_data = json.loads(Path(args.request).read_text(encoding="utf-8"))
            request = request_data.get("request", request_data)
            result = WeatherService(storage=storage).fetch_result(request, save=True)
        else:
            parser.error("provide --request FILE or --offline RESERVOIR_ID")
            return 2
        rendered = json.dumps(result, ensure_ascii=False, indent=2)
        if args.output:
            Path(args.output).write_text(rendered + "\n", encoding="utf-8")
        print(rendered)
        return 0
    except (OSError, json.JSONDecodeError, WeatherError, WeatherStorageError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
