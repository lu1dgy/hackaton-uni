"""Convert Max's AlgaDoc workbook to the offline reference used by the panel."""
import argparse
import hashlib
import json
import math
import re
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

DEST = Path(__file__).with_name("species.json")
DIMENSIONS = ("cell_diameter", "cell_length", "cell_width", "colony_diameter",
              "filament_width", "filament_length")
REFERENCE = DEST.parent / "reference"
SNAPSHOT = REFERENCE / "AlgaDoc-37b28f8.json"
REVIEW = REFERENCE / "AlgaDoc-morphometry.json"
SNAPSHOT_SHA256 = "17e5a1d97e6ecf7be2911cb2f3fca4ac89a456dab86a84e0a64ed2de4e67707c"


def read_snapshot():
    data = SNAPSHOT.read_bytes()
    if hashlib.sha256(data).hexdigest() != SNAPSHOT_SHA256:
        raise ValueError("Исходная выгрузка 37b28f8 изменилась")
    return json.loads(data)


def size_label(status, lo, hi):
    """Keep a point, a mean, a one-sided limit and a range distinct."""
    def decimal(value):
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"Недопустимый размер {value!r}")
        return str(value).removesuffix(".0").replace(".", ",")

    if status in ("upper_bound", "approx_upper_bound") and lo is None:
        return ("до ≈" if status.startswith("approx") else "до ") + decimal(hi)
    if status == "lower_bound" and hi is None:
        return "более " + decimal(lo)
    left, right = decimal(lo), decimal(hi)
    points = {"reported_point": "", "approx_reported_point": "≈", "reported_mean": "среднее "}
    ranges = {"reported_range": "", "typical_range": "обычно ", "approx_reported_range": "≈",
              "sample_means_range": "средние "}
    if status in points and lo == hi:
        return points[status] + left
    if status in ranges and lo < hi:
        return ranges[status] + left + "–" + right
    raise ValueError(f"Статус {status!r} несовместим с границами {lo}, {hi}")


def add_size_source(row, source_id, url):
    if row["source_urls"].setdefault(source_id, url) != url:
        raise ValueError(f"Источник {source_id} уже связан с другим URL")
    if source_id not in row["source_codes"]:
        row["source_codes"].append(source_id)
    ids = [s.strip() for s in (row["size_source_ids"] or "").split(",") if s.strip()]
    if source_id not in ids:
        ids.append(source_id)
        row["size_source_ids"] = ", ".join(ids)
        row["size_source_urls"] = " | ".join(row["source_urls"][i] for i in ids)


def apply_review(rows, review=None):
    """Add field-level references only to exact matches still marked no_data."""
    if review is None:
        review = json.loads(REVIEW.read_text(encoding="utf8"))
    by_id = {r["taxon_id"]: r for r in rows}
    if len(by_id) != len(rows):
        raise ValueError("Повторный taxon_id")
    seen = set()
    for entry in review["entries"]:
        code, dim = entry["taxon_id"], entry["dimension"]
        if dim not in DIMENSIONS or (code, dim) in seen:
            raise ValueError(f"Некорректное или повторное поле {code} {dim}")
        seen.add((code, dim))
        row = by_id.get(code)
        if row is None:
            continue  # A workbook may contain only part of the catalogue.
        if row["scientific_name"] != entry["scientific_name"] or row["code"] != code:
            raise ValueError(f"Изменился таксон {code}. Проверьте привязку источников")
        if row[dim + "_status"] != "no_data":
            continue
        if any(row.get(dim + suffix) is not None for suffix in
               ("_min_um", "_max_um", "_um", "_source_id")):
            raise ValueError(f"Противоречивый пропуск {code} {dim}")
        refs = [dict(ref, **review["sources"][ref["id"]]) for ref in entry["sources"]]
        if not refs or not entry["note_ru"].strip() or any(
                not (ref["title"].strip() and ref["locator"].strip()
                     and re.match(r"^https?://[^ /]+", ref["url"])) for ref in refs):
            raise ValueError(f"Нет обоснования для {code} {dim}")
        checked = date.fromisoformat(entry.get("reviewed_on", review["reviewed_on"]))
        evidence = dict(reviewed_on=checked.isoformat(), note_ru=entry["note_ru"], sources=refs)
        status = entry["status"]
        if status == "no_data":
            if any(entry.get(k) is not None for k in ("min_um", "max_um", "source_name")):
                raise ValueError(f"Число или привязка для пропуска {code} {dim}")
        else:
            lo, hi = entry["min_um"], entry["max_um"]
            label = size_label(status, lo, hi)
            if not entry["source_name"].strip():
                raise ValueError(f"Нет названия таксона в источнике {code} {dim}")
            evidence["source_name"] = entry["source_name"]
            primary = refs[0]
            add_size_source(row, primary["id"], primary["url"])
            row.update({dim + "_min_um": lo, dim + "_max_um": hi, dim + "_status": status,
                        dim + "_source_id": primary["id"], dim + "_um": label})
        row.setdefault("morphometry_review", {})[dim] = evidence
    return rows


def from_export(records, sources):
    cards = {r["B"]: r for r in records("Виды", "Таксон")}
    result = []
    table = records("Выгрузка", "scientific_name", include_header=True)
    headers = next(table)
    for data in table:
        row = {name: data.get(col) or None for col, name in headers.items()}
        card = cards.pop(row["code"])
        if card["C"] != row["scientific_name"]:
            raise ValueError(f"Название не совпадает для {row['code']}")
        for dim, col in zip(DIMENSIONS, "GHIJKL"):
            for bound in ("min", "max"):
                key = f"{dim}_{bound}_um"
                if row[key] is not None:
                    row[key] = float(row[key])
            if row[dim + "_status"] not in ("not_applicable", "no_data"):
                row[dim + "_um"] = card[col].split(" [")[0]
        codes = list(dict.fromkeys(code.strip() for field in (
            "size_source_ids", "regional_source_ids", "lab_source_ids",
            "filter_source_ids", "legacy_source_ids")
            for code in (row[field] or "").split(",") if code.strip()))
        row.update(legacy_id=re.sub(r"[^a-z0-9]+", "-", card["C"].lower()).strip("-"),
                   group=card["E"], rank_note=card["D"], habitat=card["P"],
                   season_note=card["T"], features=card["X"], analyte_to_check=card["Z"],
                   filter_basis=card["AF"], source_codes=codes,
                   source_urls={code: sources[code] for code in codes},
                   source_url=sources[codes[0]])
        result.append(row)
    if cards:
        raise ValueError(f"В выгрузке отсутствуют записи {list(cards)}")
    return apply_review(result)


def read_reference(path):
    with ZipFile(path) as z:
        def xml(name):
            return ET.fromstring(z.read(name))

        shared = ["".join(s.itertext()) for s in xml("xl/sharedStrings.xml")] if (
            "xl/sharedStrings.xml" in z.namelist()) else []
        links = {r.get("Id"): r.get("Target") for r in xml("xl/_rels/workbook.xml.rels")}
        sheets = {s.get("name"): links[s.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")]
                  for s in xml("xl/workbook.xml").findall(".//{*}sheet")}

        def records(name, heading, include_header=False):
            target = sheets[name]
            table = xml(target.lstrip("/") if target.startswith("/") else "xl/" + target)
            started = False
            for row in table.findall(".//{*}row"):
                data = {}
                for c in row.findall("{*}c"):
                    value = c.findtext("{*}v") or ""
                    if c.get("t") == "inlineStr":
                        value = "".join(c.itertext())
                    elif c.get("t") == "s":
                        value = shared[int(value)]
                    data[c.get("r").rstrip("0123456789")] = value.strip()
                if data.get("B") in ("Код", "code") and data.get("C") == heading:
                    started = True
                    if include_header:
                        yield data
                elif started and data.get("B"):
                    yield data
            if not started:
                raise ValueError(f"Проверьте заголовки листа {name}")

        sources = {r["B"]: r["G"] for r in records("Источники", "Тип")}
        updated = "Выгрузка" in sheets
        result = from_export(records, sources) if updated else []
        for row in (() if updated else records("Виды", "Таксон")):
            name = row["C"]
            key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
            codes = [s.strip() for s in row["N"].split(",")]
            result.append(dict(taxon_id=key, code=row["B"], scientific_name=name,
                               rank_note=row.get("D"), group=row.get("E"), habitat=row.get("F"),
                               season_note=row.get("I"), features=row.get("J"),
                               analyte_to_check=row.get("L"), source_codes=codes,
                               source_url=sources[codes[0]]))
        for field in ("taxon_id", "code"):
            ids = {r[field] for r in result}
            if not result or "" in ids or len(ids) != len(result):
                raise ValueError(f"Проверьте идентификаторы {field}")
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("workbook", nargs="?", type=Path)
    source.add_argument("--snapshot", action="store_true", help="Пересобрать из выгрузки 37b28f8")
    parser.add_argument("--output", type=Path, default=DEST)
    args = parser.parse_args()
    if args.output.resolve() in (SNAPSHOT.resolve(), REVIEW.resolve()):
        parser.error("Для результата укажите путь, отличный от исходной выгрузки и реестра")
    rows = apply_review(read_snapshot()) if args.snapshot else read_reference(args.workbook)
    if args.output.resolve() == DEST.resolve() and "cell_width_status" not in rows[0]:
        parser.error("В книге нет листа Выгрузка. Для старой схемы укажите отдельный --output")
    args.output.write_text(json.dumps(rows, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                           encoding="utf8")
    print(len(rows), args.output)
