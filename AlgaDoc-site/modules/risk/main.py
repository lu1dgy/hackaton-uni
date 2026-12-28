"""Обработка сохранённых выгрузок без сетевых запросов."""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if not __package__:
    sys.path.insert(0, str(HERE.parents[1]))
    from modules.risk.engine import analyze, load_settings
    from modules.risk.report import render
else:
    from .engine import analyze, load_settings
    from .report import render


def process(path, output):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    rows = data if isinstance(data, list) else [data]
    cfg = load_settings()
    results, details = [], []
    for index, row in enumerate(rows, 1):
        try:
            request = row["request"]
            risk, audit = analyze(request, row.get("weather"), row.get("water"),
                                  archive=True, settings=cfg)
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError) as exc:
            raise ValueError(f"{path.name}, запись {index}: {exc}") from exc
        results.append({"request": request, "risk": risk, "data_quality": audit["data_quality"]})
        details.append({"request": request, "diagnostics": audit})
        print(request["reservoir_id"], risk["mode"], risk["status"], risk["action_id"],
              "quality=" + audit["data_quality"]["level"])
    output.mkdir(parents=True, exist_ok=True)
    (output / f"{path.stem}_report.html").write_text(render(results, details, cfg), encoding="utf-8")
    for suffix, content in (("results", results), ("diagnostics", details)):
        target = output / f"{path.stem}_{suffix}.json"
        if target.resolve() == path.resolve():
            raise ValueError("Нельзя перезаписать исходный файл")
        target.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--out", type=Path, default=HERE / "outputs")
    args = parser.parse_args()
    paths = args.files or [HERE.parents[1] / "tasks" / name
                           for name in ("real.json", "checks.json", "demo.json")]
    try:
        for path in paths:
            process(path, args.out)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Ошибка: {exc}\n")


if __name__ == "__main__":
    main()
