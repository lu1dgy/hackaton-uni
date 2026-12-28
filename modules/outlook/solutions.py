"""Build the AlgaDoc lake evidence used to compare management options offline.

Dates describe sampling, not when reports reached an operator. These summaries
are for the current atlas, never for retrospective forecast validation.
"""
import argparse
import datetime as dt
import gzip
import json
import math
from pathlib import Path
import zipfile


DATA = Path(__file__).resolve().parent / 'data'
ASSETS = DATA.parents[2] / 'design' / 'globe' / 'assets'
OUTPUT = ASSETS / 'AlgaDoc-solutions.json'
TOTALS = ('total_phosphorus', 'total_nitrogen')


def nutrients(records, issued):
    """Keep one dated station result per analyte. Never average sites or limits."""
    latest = {}
    for values in records['observations']:
        row = dict(zip(records['columns'], values, strict=True))
        name = row['analyte']
        if (row['date'] > issued or row['unit'] not in ('mg P/L', 'mg N/L')
                or name.endswith('_unspecified')):
            continue
        # Same-day samples may be from different stations, depths or methods.
        # Break ties by source and record identity, independently of the value.
        key = (row['date'], row['source'], row['station'], row['id'])
        if name in latest and latest[name][0] >= key:
            continue
        below = row['qualifier'] == 'lt'
        if row['qualifier'] not in ('eq', 'lt'):
            continue
        amount = float(row['reported_bound' if below else 'value'])
        if not math.isfinite(amount) or amount < 0:
            raise ValueError(f"Invalid nutrient result {row['id']}")
        sample = {k: row[k] for k in ('date', 'station', 'analyte', 'unit', 'source')}
        sample.update(value=None if below else amount, bound=amount if below else None)
        latest[name] = (key, sample)
    others = sorted(latest.keys() - set(TOTALS),
                    key=lambda k: (latest[k][1]['date'], k), reverse=True)
    return [latest[k][1] for k in (*TOTALS, *others) if k in latest][:3]


def inflow(records, issued):
    """Recompute the source summary so even its count excludes later dates."""
    candidates = []
    for flow in records['flows']:
        if flow['kind'] != 'inflow':
            continue
        rows = [pair for pair in flow['series'] if pair[0] <= issued]
        if rows:
            meta = {k: v for k, v in flow.items() if k != 'series'}
            candidates.append(dict(meta, first=rows[0][0], latest=rows[-1], n=len(rows)))
    return max(candidates, key=lambda item: item['latest'][0], default=None)


def build(issued, catalogue):
    """Return a compact index keyed by the published HydroLAKES identifiers."""
    issued = dt.date.fromisoformat(str(issued)).isoformat()
    with gzip.open(DATA / 'AlgaDoc-water-context.json.gz') as source:
        context = json.load(source)
    observations = json.loads((ASSETS / 'AlgaDoc-occurrences.json').read_bytes())
    if observations['version'] != 1:
        raise ValueError('Unrecognized occurrence index')
    lakes, sources = {}, {}
    with zipfile.ZipFile(DATA / 'AlgaDoc-water-context.zip') as archive:
        for lake in sorted(map(str, catalogue), key=int):
            info = context.get(lake, {})
            exchange = info.get('exchange', {})
            entry = {}
            if exchange.get('status') == 'estimated':
                entry['residence'] = exchange['residence_days']
                sources['HydroLAKES'] = dict(url='https://doi.org/10.1038/ncomms13603',
                                           label='HydroLAKES · WaterGAP · ' + exchange['period'])
            if lake in archive.NameToInfo:
                records = json.loads(archive.read(lake))
                flow = inflow(records, issued)
                if flow:
                    entry['inflow'] = flow
                samples = nutrients(records, issued)
                if samples:
                    entry['nutrients'] = samples
                    for sample in samples:
                        key = sample['source']
                        ref = info['chemistry']['sources'][key]
                        sources[key] = dict(url=ref['url'], label=key.replace('_', ' '))
            triples = {(date, code, source) for date, code, source, *_ in
                       observations['lakes'].get(lake, ()) if date <= issued}
            if triples:
                entry['taxa'] = [list(v) for v in sorted(triples, reverse=True)]
                for _, code, key in triples:
                    if code not in observations['names']:
                        raise ValueError(f'Unknown occurrence code {code}')
                    ref = observations['sources'][key]
                    sources[key] = dict(url=ref['url'], label=ref['title'])
            if entry:
                lakes[lake] = entry
    return dict(version=1, issued=issued, lakes=lakes, sources=dict(sorted(sources.items())))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Verify the published evidence')
    args = parser.parse_args()
    atlas = json.loads((ASSETS / 'AlgaDoc-outlook.json').read_bytes())
    data = build(atlas['issued'], atlas['catalogue'])
    if args.check:
        if not OUTPUT.exists() or json.loads(OUTPUT.read_bytes()) != data:
            parser.error('Stale or missing AlgaDoc-solutions.json. Run again without --check.')
    else:
        OUTPUT.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':'),
                                     allow_nan=False), encoding='utf-8')
    print('AlgaDoc', data['issued'], len(data['lakes']), 'lakes with evidence',
          {k: sum(k in v for v in data['lakes'].values())
           for k in ('residence', 'inflow', 'nutrients', 'taxa')})


if __name__ == '__main__':
    main()
