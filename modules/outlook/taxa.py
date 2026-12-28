"""Build the English AlgaDoc reference. No site occurrence is inferred."""
import argparse
import json
import math
import re
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
ENGLISH = Path(__file__).with_name('AlgaDoc-taxa.en.json')
DEST = ROOT / 'design/globe/assets/AlgaDoc-taxa.json'
TEXT = ('name', 'group', 'shape', 'rank', 'regional', 'analyte', 'filter')
FIELDS=('cell_diameter','cell_width','cell_length','filament_width','filament_length','colony_diameter')


def catalogue(species, english):
    # Codes can be reassigned on import. Check the scientific name before joining.
    missing = {r['code'] for r in species} ^ english.keys()
    if missing:
        raise ValueError(f'English taxon reference differs from species.json for {sorted(missing)}')
    out={}
    for r in species:
        code=r['code']
        entry = english[code]
        if code in out or entry.get('name') != r['scientific_name']:
            raise ValueError(f'Duplicate or mismatched taxon {code}')
        for field in TEXT:
            value = entry.get(field)
            if not isinstance(value, str) or not value.strip() or re.search(r'[\u0400-\u052f]', value):
                raise ValueError(f'English text required for {code}.{field}')
        dims={}
        for f in FIELDS:
            lo,hi=r[f+'_min_um'],r[f+'_max_um']
            if lo is not None or hi is not None:
                if lo is not None:assert math.isfinite(lo) and lo>0
                if hi is not None:assert math.isfinite(hi) and hi>0
                if hi is not None and lo is not None:assert lo<=hi
                dims[f]=[lo,hi,r[f+'_status'],r[f+'_source_id']]
        sources={k:u for k,u in r['source_urls'].items()if u and urlsplit(u).scheme in ('https','http') and urlsplit(u).hostname}
        out[code] = {field: entry[field] for field in TEXT}
        out[code].update(habitat=r['water_type_keys'], size=dims,
                         season_status=r['regional_season_status'], evidence=r['filter_evidence'], sources=sources)
    return out


def build(check=False):
    species = json.loads((ROOT / 'modules/risk/species.json').read_bytes())
    out = catalogue(species, json.loads(ENGLISH.read_bytes()))
    if check:
        if json.loads(DEST.read_bytes()) != out:
            raise ValueError('Stale AlgaDoc taxon reference. Run python3 -m modules.outlook.taxa')
    else:
        DEST.write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':'), allow_nan=False), encoding='utf-8')
    print(len(out),'taxa',sum(bool(v['size'])for v in out.values()),'with size information',sum(v['evidence']=='field_case' for v in out.values()),'with filter case reports')
    return len(out)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Check the public catalogue without rewriting it')
    build(parser.parse_args().check)
