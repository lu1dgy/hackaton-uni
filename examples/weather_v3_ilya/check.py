"""Compare v3 fixtures using Ilya's unmodified risk engine from extracted handoff."""
import argparse
import json
import sys
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("handoff_root", type=Path, help="Extracted v3 root containing modules/risk")
args = parser.parse_args()
sys.path.insert(0, str(args.handoff_root.resolve()))
from modules.risk.engine import analyze

directory = Path(__file__).resolve().parent
expected = json.loads((directory / "expected_diagnostics.json").read_text())
for name in ("full", "missing", "outage"):
    row = json.loads((directory / f"{name}.json").read_text())
    risk, diagnostics = analyze(row["request"], row["weather"], row["water"])
    assert set(risk) == {"mode", "status", "valid_until", "reasons", "limitation", "action_id"}
    actual = {"risk": risk, "diagnostics": diagnostics}
    if actual != expected[name]:
        raise SystemExit(f"{name}: diagnostics changed; inspect current risk version")
    print(name, risk["mode"], risk["status"], diagnostics["data_quality"]["level"],
          diagnostics["data_quality"]["weather_coverage"], diagnostics["weather"]["summary"])
