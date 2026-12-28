"""Build the English AlgaDoc reference. No site occurrence is inferred."""
import argparse
import json
import math
import re
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
ENGLISH = Path(__file__).with_name('AlgaDoc-taxa.en.json')
SIZE_CONTEXT = Path(__file__).with_name('AlgaDoc-size-context.json')
DEST = ROOT / 'design/globe/assets/AlgaDoc-taxa.json'
TEXT = ('name', 'group', 'shape', 'rank', 'regional', 'analyte', 'filter')
FIELDS=('cell_diameter','cell_width','cell_length','filament_width','filament_length','colony_diameter')
EXTRA_FIELDS = {'colony_width', 'colony_length', 'colony_span', 'bundle_length'}


def measurement(values, sources, label):
    """Reject undocumented values and keep estimates, means and bounds distinct."""
    lo, hi, status, source = values
    def positive(n):
        return type(n) in (int, float) and math.isfinite(n) and n > 0
    if status in ('upper_bound', 'approx_upper_bound'):
        valid = lo is None and positive(hi)
    elif status == 'lower_bound':
        valid = positive(lo) and hi is None
    elif status in ('reported_mean', 'reported_point', 'approx_reported_point'):
        valid = positive(lo) and positive(hi) and lo == hi
    else:
        valid = (status in ('reported_range', 'approx_reported_range', 'typical_range',
                            'size_class', 'sample_means_range') and
                 positive(lo) and positive(hi) and lo < hi)
    if not valid or source not in sources:
        raise ValueError(f'Invalid size or missing source for {label}')
    return values


def dimensions(row, context, sources):
    """The original workbook shares two columns for filaments and chains."""
    sizes, gaps = {}, {}
    code = row['code']

    def add_source(key, url):
        parsed = urlsplit(url)
        if (parsed.scheme not in ('https', 'http') or not parsed.hostname
                or sources.setdefault(key, url) != url):
            raise ValueError(f'Invalid or conflicting source for {code}.{key}')

    for key, url in context.get('sources', {}).items():
        add_source(key, url)
    for field in FIELDS:
        lo, hi = row[field + '_min_um'], row[field + '_max_um']
        status, source = row[field + '_status'], row[field + '_source_id']
        if status in ('no_data', 'not_applicable') and any(x is not None for x in (lo, hi, source)):
            raise ValueError(f'Conflicting size status for {code}.{field}')
        if status == 'not_applicable':
            continue
        key = field
        if field.startswith('filament_'):
            if context.get('linear') not in ('filament', 'chain'):
                raise ValueError(f'Specify chain or filament in {SIZE_CONTEXT.name} for {code}')
            key = field.replace('filament', context['linear'])
        if status == 'no_data':
            reviewed = row.get('morphometry_review', {}).get(field, {}).get('sources', [])
            gaps[key] = [ref['id'] for ref in reviewed]
            for ref in reviewed:
                add_source(ref['id'], ref['url'])
        else:
            sizes[key] = measurement([lo, hi, status, source], sources, f'{code}.{key}')
    for key, values in context.get('extra', {}).items():
        if key not in EXTRA_FIELDS or key in sizes or key in gaps:
            raise ValueError(f'Invalid additional dimension for {code}.{key}')
        sizes[key] = measurement(values, sources, f'{code}.{key}')
    result = dict(size=sizes, size_unit='µm', size_gaps=gaps)
    if 'note' in context:
        result['size_note'] = context['note']
    # A study from a different place or time cannot widen the reference range
    # or supply a measurement at the selected intake.
    for example in context.get('examples', []):
        key = example['dimension']
        lo, hi, avg = example['min_um'], example['max_um'], example['mean_um']
        measurement([lo, hi, 'reported_range', example['source']], sources, f'{code}.{key}')
        if (key not in sizes or not example['region'] or not example['period'] or
                type(avg) not in (float, int) or not lo <= avg <= hi):
            raise ValueError(f'Invalid regional example for {code}.{key}')
        result.setdefault('size_examples', []).append(example)
    return result


def catalogue(species, english):
    # Codes can be reassigned on import. Check the scientific name before joining.
    missing = {r['code'] for r in species} ^ english.keys()
    if missing:
        raise ValueError(f'English taxon reference differs from species.json for {sorted(missing)}')
    out={}
    context = json.loads(SIZE_CONTEXT.read_bytes())
    for r in species:
        code=r['code']
        entry = english[code]
        if code in out or entry.get('name') != r['scientific_name']:
            raise ValueError(f'Duplicate or mismatched taxon {code}')
        for field in TEXT:
            value = entry.get(field)
            if not isinstance(value, str) or not value.strip() or re.search(r'[\u0400-\u052f]', value):
                raise ValueError(f'English text required for {code}.{field}')
        sources={k:u for k,u in r['source_urls'].items()if u and urlsplit(u).scheme in ('https','http') and urlsplit(u).hostname}
        out[code] = {field: entry[field] for field in TEXT}
        out[code].update(dimensions(r, context.get(entry['name'], {}), sources))
        out[code].update(habitat=r['water_type_keys'],
                         season_status=r['regional_season_status'], evidence=r['filter_evidence'], sources=sources)
    return out


def build(check=False):
    species = json.loads((ROOT / 'modules/risk/species.json').read_bytes())
    out = catalogue(species, json.loads(ENGLISH.read_bytes()))
    stale = json.loads(SIZE_CONTEXT.read_bytes()).keys() - {r['name'] for r in out.values()}
    if stale:
        raise ValueError(f'Unmatched size references for {sorted(stale)}')
    if check:
        if json.loads(DEST.read_bytes()) != out:
            raise ValueError('Stale AlgaDoc taxon reference. Run python3 -m modules.outlook.taxa')
    else:
        DEST.write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':'), allow_nan=False), encoding='utf-8')
    print(len(out),'taxa',sum(bool(v['size'])for v in out.values()),'with size information',sum(v['evidence']=='field_case' for v in out.values()),'with filter case reports')
    print('Taxa with at least one size per structure (may overlap):', {
        kind: sum(any(key.startswith(kind + '_') for key in row['size']) for row in out.values())
        for kind in ('cell', 'colony', 'chain', 'filament', 'bundle')
    }, 'Missing dimensions:', sum(len(row['size_gaps']) for row in out.values()))
    return len(out)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Check the public catalogue without rewriting it')
    build(parser.parse_args().check)
