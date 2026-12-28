"""Regression checks for the AlgaDoc reference and its Excel import path."""
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from modules.risk.import_reference import (DIMENSIONS, REVIEW, apply_review, read_reference,
                                           read_snapshot, size_label)
from modules.risk.operator_checks import load_catalog


def workbook_fixture(path, rows):
    """Build the OOXML parts read by the importer, using original, unreviewed values."""
    def column(n):
        prefix, last = divmod(n, 26)
        return (chr(64 + prefix) if prefix else "") + chr(65 + last)

    names = list(rows[0])
    headers = {column(i): k for i, k in enumerate(names[:names.index("filter_source_ids")+1])}
    sheets = {"Виды": [{"B": "Код", "C": "Таксон"}], "Выгрузка": [headers],
              "Источники": [{"B": "Код", "C": "Тип"}]}
    urls = {}
    for r in rows:
        urls.update(r["source_urls"])
        card = dict(B=r["code"], C=r["scientific_name"], D=r["rank_note"], E=r["group"],
                    P=r["habitat"], T=r["season_note"], X=r["features"],
                    Z=r["analyte_to_check"], AF=r["filter_basis"])
        for col, dim in zip("GHIJKL", DIMENSIONS):
            card[col] = r.get(dim + "_um")
        sheets["Виды"].append(card)
        sheets["Выгрузка"].append({col: r[key] for col, key in headers.items()})
    sheets["Источники"].extend({"B": k, "G": v} for k, v in urls.items())

    book, rels = ET.Element("workbook"), ET.Element("Relationships")
    tabs = ET.SubElement(book, "sheets")
    with ZipFile(path, "w") as z:
        for i, (name, records) in enumerate(sheets.items(), 1):
            filename = f"worksheets/sheet{i}.xml"
            ET.SubElement(tabs, "sheet", {"name": name,
                "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id": str(i)})
            ET.SubElement(rels, "Relationship", Id=str(i), Target=filename)
            sheet = ET.Element("worksheet")
            data = ET.SubElement(sheet, "sheetData")
            for j, record in enumerate(records, 1):
                row = ET.SubElement(data, "row")
                for col, value in record.items():
                    if value is not None:
                        cell = ET.SubElement(row, "c", t="inlineStr", r=f"{col}{j}")
                        ET.SubElement(ET.SubElement(cell, "is"), "t").text = str(value)
            z.writestr("xl/" + filename, ET.tostring(sheet, encoding="utf-8"))
        z.writestr("xl/workbook.xml", ET.tostring(book, encoding="utf-8"))
        z.writestr("xl/_rels/workbook.xml.rels", ET.tostring(rels, encoding="utf-8"))


class MorphometryTests(unittest.TestCase):
    def setUp(self):
        self.base = read_snapshot()
        self.rows = load_catalog()
        self.review = json.loads(REVIEW.read_text(encoding="utf8"))

    def test_rebuild_and_idempotence(self):
        self.assertEqual(apply_review(self.base), self.rows)
        self.assertEqual(apply_review(self.base), self.rows)

    def test_repeat_xlsx_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "AlgaDoc-test.xlsx"
            workbook_fixture(path, self.base)
            for _ in range(2):
                self.assertEqual(read_reference(path), self.rows)

    def test_audit_covers_only_and_all_original_gaps(self):
        statuses = Counter(r[d+"_status"] for r in self.base for d in DIMENSIONS)
        self.assertEqual((len(self.base), statuses["no_data"], statuses["not_applicable"]),
                         (89, 73, 281))
        gaps = {(r["taxon_id"], d) for r in self.base for d in DIMENSIONS
                if r[d+"_status"] == "no_data"}
        self.assertCountEqual([(e["taxon_id"], e["dimension"]) for e in self.review["entries"]],
                              list(gaps))
        self.assertCountEqual([(r["taxon_id"], d) for r in self.rows
                               for d in r.get("morphometry_review", {})], list(gaps))
        dates = {(e["taxon_id"], e["dimension"]): e.get("reviewed_on", self.review["reviewed_on"])
                 for e in self.review["entries"]}
        self.assertEqual([r["code"] for r in self.base], [r["code"] for r in self.rows])
        for old, new in zip(self.base, self.rows):
            allowed = {"size_source_ids", "size_source_urls", "source_urls", "source_codes",
                       "morphometry_review"}
            for d, review in new.get("morphometry_review", {}).items():
                self.assertTrue(review["note_ru"] and review["sources"])
                self.assertEqual(review["reviewed_on"], dates[new["taxon_id"], d])
                if new[d+"_status"] == "no_data":
                    self.assertNotIn(d+"_um", new)
                    self.assertNotIn("source_name", review)
                    continue
                allowed.update(d+s for s in ("_min_um", "_max_um", "_um", "_status", "_source_id"))
                source = review["sources"][0]
                self.assertEqual(new[d+"_source_id"], source["id"])
                self.assertEqual(new["source_urls"][source["id"]], source["url"])
                self.assertIn(source["id"], new["size_source_ids"].split(", "))
                self.assertIn(source["id"], new["source_codes"])
                self.assertEqual(new[d+"_um"], size_label(new[d+"_status"], new[d+"_min_um"],
                                                          new[d+"_max_um"]))
            for k in (old.keys() | new.keys()) - allowed:
                self.assertEqual(old[k], new[k], (old["code"], k))
            self.assertTrue(old["source_urls"].items() <= new["source_urls"].items())
            self.assertEqual(new["size_source_urls"].split(" | "),
                             [new["source_urls"][s] for s in new["size_source_ids"].split(", ")])

    def test_newer_workbook_values_win_and_new_taxa_are_untouched(self):
        row = next(r for r in self.base if r["code"] == "M48")
        row.update(cell_length_min_um=11, cell_length_max_um=12, cell_length_um="11–12",
                   cell_length_status="reported_range", cell_length_source_id="SIZE-89",
                   cell_diameter_status="not_applicable")
        extra = dict(row, code="X01", taxon_id="X01")
        apply_review([row, extra])
        self.assertEqual(row["cell_length_um"], "11–12")
        self.assertEqual(row["cell_diameter_status"], "not_applicable")
        self.assertEqual(set(row["morphometry_review"]), {"cell_width"})
        self.assertNotIn("morphometry_review", extra)

    def test_reject_wrong_taxon_duplicate_or_missing_evidence(self):
        row = next(r for r in self.base if r["code"] == "C05")
        with self.assertRaises(ValueError):
            apply_review([dict(row, scientific_name="Dolichospermum flos-aquae")])
        entry = next(e for e in self.review["entries"] if e["taxon_id"] == "C05")
        for entries in ([entry, entry], [dict(entry, sources=[])],
                        [dict(entry, note_ru="")], [dict(entry, status="no_data")]):
            with self.subTest(entries=len(entries)), self.assertRaises(ValueError):
                apply_review(read_snapshot(), dict(self.review, entries=entries))

    def test_source_and_date_attached_to_one_field(self):
        entry = next(e for e in self.review["entries"] if e["taxon_id"] == "C19"
                     and e["dimension"] == "cell_width")
        entry["reviewed_on"] = "2026-12-28"
        row = next(r for r in self.base if r["code"] == "C19")
        apply_review([row], self.review)
        notes = row["morphometry_review"]
        self.assertEqual(notes["cell_width"]["reviewed_on"], "2026-12-28")
        self.assertEqual(notes["colony_diameter"]["reviewed_on"], self.review["reviewed_on"])
        self.assertNotEqual(row["cell_width_source_id"], row["colony_diameter_source_id"])
        self.assertNotEqual(row["cell_width_source_id"], row["filament_width_source_id"])

    def test_reject_malformed_measurements(self):
        for status, lo, hi in [("reported_range", 7, 4), ("reported_range", 6, 6),
                               ("upper_bound", 1, 2), ("reported_point", None, 5),
                               ("reported_mean", 1, 2), ("reported_range", 0, 2),
                               ("reported_range", True, 5), ("reported_range", 3, float("inf")),
                               ("reported_range", float("nan"), 3), ("unverified", 3, 5)]:
            with self.subTest(status=status, lo=lo, hi=hi), self.assertRaises(ValueError):
                size_label(status, lo, hi)

    def test_specific_measurements_and_gaps(self):
        rows = {r["code"]: r for r in self.rows}
        self.assertEqual(rows["C12"]["filament_width_um"], "2–15")
        self.assertIn("2–8", rows["C12"]["morphometry_review"]["filament_width"]["note_ru"])
        self.assertEqual(rows["C13"]["filament_length_um"], "средние 212–326")
        self.assertEqual(rows["C16"]["filament_width_status"], "reported_point")
        self.assertEqual(rows["C16"]["filament_length_status"], "no_data")
        self.assertEqual(rows["C19"]["cell_width_um"], "обычно 7–11")
        self.assertEqual(rows["C19"]["filament_width_um"], "10–12")
        self.assertEqual(rows["C19"]["colony_diameter_um"], "45–160")
        self.assertEqual(rows["C20"]["colony_diameter_um"], "90–360")
        self.assertEqual(rows["M10"]["filament_length_um"], "до 2000")
        self.assertIsNone(rows["M10"]["filament_length_min_um"])
        self.assertEqual(rows["M32"]["filament_length_um"], "среднее 150")
        self.assertEqual(rows["M48"]["cell_length_um"], "≈6")
        self.assertEqual(rows["M48"]["cell_diameter_um"], "4–6")
        self.assertEqual(rows["M48"]["cell_width_status"], "no_data")
        self.assertEqual(sum(len(r.get("morphometry_review", {})) for r in self.rows), 73)
        self.assertEqual(sum(r[d+"_status"] == "no_data" for r in self.rows for d in DIMENSIONS), 35)
