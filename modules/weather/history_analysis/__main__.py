"""Offline CLI; never accesses the network or rewrites upstream CSVs."""
import argparse
import json
from pathlib import Path
from .analysis import Archive, historical_context, attach_to_assessment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("weather_csv", type=Path)
    parser.add_argument("--reservoir-id", required=True)
    parser.add_argument("--site-id", required=True)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--event", help="ISO UTC date or timezone-aware observed_at")
    selection.add_argument("--events", type=Path, help="JSON array of dates/timestamps")
    parser.add_argument("--assessment", type=Path, help="Optional existing assessment JSON object")
    parser.add_argument("--no-seasonal", action="store_true")
    args = parser.parse_args()
    try:
        archive = Archive.read(args.weather_csv, reservoir_id=args.reservoir_id, site_id=args.site_id)
        kwargs = {"seasonal": not args.no_seasonal}
        if args.assessment and args.events:
            raise ValueError("--assessment requires a single --event")
        if args.events:
            events = json.loads(args.events.read_text(encoding="utf-8-sig"))
            if not isinstance(events, list) or not all(isinstance(x, str) for x in events):
                raise ValueError("--events requires a JSON array of timestamp strings")
            result = [historical_context(archive, event, **kwargs) for event in events]
        elif args.assessment:
            assessment = json.loads(args.assessment.read_text(encoding="utf-8-sig"))
            result = attach_to_assessment(archive, assessment, event_time=args.event, **kwargs)
        else:
            result = historical_context(archive, args.event, **kwargs)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.exit(2, f"historical analysis: {exc}\n")


if __name__ == "__main__":
    main()
