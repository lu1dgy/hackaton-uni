"""Convert Max's AlgaDoc workbook to the offline reference used by the panel."""
import argparse
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

DEST = Path(__file__).with_name("species.json")


def read_reference(path):
    with ZipFile(path) as z:
        def xml(name):
            return ET.fromstring(z.read(name))

        shared = ["".join(s.itertext()) for s in xml("xl/sharedStrings.xml")] if (
            "xl/sharedStrings.xml" in z.namelist()) else []
        links = {r.get("Id"): r.get("Target") for r in xml("xl/_rels/workbook.xml.rels")}
        sheets = {s.get("name"): links[s.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")]
                  for s in xml("xl/workbook.xml").findall(".//{*}sheet")}

        def records(name, heading):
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
                if data.get("B") == "Код" and data.get("C") == heading:
                    started = True
                elif started and data.get("B"):
                    yield data
            if not started:
                raise ValueError(f"Проверьте заголовки листа {name}")

        sources = {r["B"]: r["G"] for r in records("Источники", "Тип")}
        result = []
        for row in records("Виды", "Таксон"):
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
