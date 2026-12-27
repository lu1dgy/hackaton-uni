"""Build explicitly simulated handoff responses without a network or real cache."""
import importlib.util
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("water_examples", root / "water.py")
water = importlib.util.module_from_spec(spec)
spec.loader.exec_module(water)
out = root / "examples"
out.mkdir(exist_ok=True)
point = json.loads((root / "checks.json").read_text("utf-8-sig"))[1]
stamp = "2026-12-27T18:00:00Z"
scene = {"id": "simulation-land-scene",
         "properties": {"datetime": "2026-12-25T08:00:00Z"}}
with tempfile.TemporaryDirectory() as temp, \
        patch.object(water, "CACHE_PATH", Path(temp) / "water.sqlite3"), \
        patch.object(water, "utcnow", return_value=stamp):
    with patch.object(water, "search_scenes", side_effect=water.requests.ConnectionError):
        failure = water.fetch(point)
    with patch.object(water, "search_scenes", return_value=[scene]), \
            patch.object(water, "sample", return_value=None):
        empty = water.fetch(point)
    for name, payload in (("water_source_unavailable.json", failure),
                          ("water_valid_empty.json", empty)):
        payload["water"]["mode"] = "simulation"
        payload["water"]["limitation"] = "Симуляция для проверки интерфейса. " + payload["water"]["limitation"]
        (out / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", "utf-8")
