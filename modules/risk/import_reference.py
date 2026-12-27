"""Convert Max's AlgaDoc workbook to the offline reference used by the panel."""
import argparse
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

DEST = Path(__file__).with_name("species.json")
DIMENSIONS = ("cell_diameter", "cell_length", "cell_width", "colony_diameter",
              "filament_width", "filament_length")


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
    return result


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
    parser.add_argument("workbook", type=Path)
    rows = read_reference(parser.parse_args().workbook)
    DEST.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(len(rows), DEST)
