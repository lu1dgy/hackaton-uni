"""Paired Kinneret hindcast for the experimental RONI overlay on the locked OLCI forecast.

Run python3 -B tests/AlgaDoc-audit/AlgaDoc-enso-olci.py from the project root.
The report includes the local OLCI extract for offline replication. Use --refresh-local
to replace that extract from fresh.olci() if the research cache is available.
"""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from modules.outlook import enso, fresh, updated
from modules.outlook.archive import DATA, day, iso, load
from modules.outlook.features import HORIZONS, NAMES, START, bounds, build
from modules.outlook.forecast import archive, read
from modules.outlook.prepare import held
from modules.outlook.train_enso import train

LAKE = '1414'
OUT = Path(__file__).with_suffix('.json')
FROZEN = DATA.parent / 'reference/AlgaDoc-OLCI-lag-inputs.json.gz'
GAP = read('lag-test')['cci_gap']
assert GAP == 1458


def observations(rows):
    return [[iso(d), *values] for d, *values in rows
            if day('2021-01-01') - updated.MAX_AGE <= d < day('2023-01-01')]


def evaluate(water, meta, samples, year, lead, fit):
    start, end = day(f'{year}-01-01'), day(f'{year+1}-01-01')
    transfer = read('transfer')
    locked = read('lag-test')[str(lead)]['locked_transfer']
    assert all(locked[k] == transfer[str(lead)]['olci'][k] for k in ('weights', 'intercept'))
    assert transfer[str(lead)]['olci']['enabled']
    counts = Counter()
    rows = []
    # Anchor to the original seven-day lag_trial grid. No week crosses the year boundary.
    for issue in range(START, end-lead-6, 7):
        if issue < start:
            continue
        counts['issued'] += 1
        available = [s for s in samples if day(s[0]) <= issue - updated.MIN_AGE['olci']]
        history = water[water[:, 0] <= issue-GAP]
        built = build(history, meta, [issue], lead)
        if not built or not built[1][0]:
            counts['insufficient_history'] += 1
            continue
        x, _, p80, _ = built
        features = dict(zip(NAMES, x[0]))
        window = dict(status='ok', start=iso(issue+lead), lead=lead, mode='season',
                      p80=round(float(p80), 5), probability=round(float(features['recent_season_rate']), 5))
        updated.apply(transfer, {'olci': {'tail': available}}, features, issue, window)
        if window['mode'] != 'olci':
            counts['no_eligible_olci'] += 1
            continue
        date = iso(issue)
        climate = enso.signal(date, replay=True)
        overlay = enso.comparison(window, climate['value'], fit, None)
        assert not overlay['applied']
        if overlay['candidate'] is None:
            counts[overlay['status']] += 1
            continue
        # Read targets only after both estimates have been issued.
        median, n = bounds(water, np.array([issue]), lead)
        if n[0] < 2:
            counts['insufficient_target_days'] += 1
            continue
        rows.append(dict(issued=date, scene=window['input_date'], roni_month=climate['month'],
                         roni_c=climate['value'], target_start=window['start'], days=int(n[0]),
                         exceeded=int(median[0] > p80), olci=window['probability'],
                         candidate=overlay['candidate']))
    assert counts['issued'] == sum(counts.values()) - counts['issued'] + len(rows)
    values = [r['roni_c'] for r in rows]

    def brier(key):
        return round(sum((r[key]-r['exceeded'])**2 for r in rows)/len(rows), 8) if rows else None

    return dict(lead_days=lead, weeks=len(rows), scenes=len({r['scene'] for r in rows}),
                events=sum(r['exceeded'] for r in rows), roni_c=[min(values), max(values)] if rows else None,
                brier_olci=brier('olci'), brier_olci_enso=brier('candidate'), coverage=counts, rows=rows)


def main(refresh):
    if refresh or not OUT.exists():
        local = observations(fresh.olci()[0].get(LAKE, []))
        if not local:
            raise RuntimeError('Research cache unavailable. Use the packaged audit JSON to replay.')
    else:
        local = json.loads(OUT.read_bytes())['local_olci']
    assert hashlib.sha256(FROZEN.read_bytes()).hexdigest() == read('lag-test')['input_sha256']
    frozen = observations(json.loads(gzip.decompress(FROZEN.read_bytes())).get(LAKE, []))
    meta, water = read('lakes')[LAKE], load(archive(), LAKE)
    assert held(*meta[:2]) and np.all(np.diff(water[:, 0]) > 0)
    fits = {}
    for lead in HORIZONS:
        fit = fits[lead] = enso.models()[enso.model_key(enso.CCI, lead)][LAKE]
        # Verify the published coefficients from pre-2017 targets alone. Never use later
        # validation or selection scores to choose a correction, lake, year or horizon.
        historical, _ = train(water[water[:, 0] < START], enso.CCI, lead)
        assert all(fit[k] == historical[k] for k in ('slopes', 'support', 'p80'))
    out = dict(schema='AlgaDoc-enso-olci/1', lake_id=int(LAKE), lake='Kinneret / Tiberias',
               target='Weekly Lakes_cci chlorophyll-a median above the 2002–2016 local daily P80',
               p80_mg_m3=fits[14]['p80'], minimum_target_days=2, cci_delay_days=GAP,
               olci_age_days=[updated.MIN_AGE['olci'], updated.MAX_AGE], roni_lag_months=enso.LAG,
               primary='fresh_olci / 2022', comparison='2021 reported separately. Frozen lag_trial inputs overlap the local extract.',
               limitations=['Retrospective product versions and simulated availability. Previously examined years.',
                            'A scene can support multiple issues. Weeks are not independent climate episodes.'],
               local_columns=['date', 'valid', 'total', 'chl', 'sd', 'median', 'tsm', 'tsm_sd', 'tsm_median'],
               local_olci=local)
    for name, samples in [('fresh_olci', local), ('frozen_lag_trial', frozen)]:
        assert [s[0] for s in samples] == sorted({s[0] for s in samples})
        out[name] = {}
        for year in (2022, 2021):
            results = [evaluate(water, meta, samples, year, h, fits[h]) for h in HORIZONS]
            out[name][str(year)] = results
            for r in results:
                print(name, year, {k:v for k,v in r.items() if k != 'rows'})
    values = [row['roni_c'] for group in ('fresh_olci', 'frozen_lag_trial')
              for runs in out[group].values() for result in runs for row in result['rows']]
    if values and max(values) < 0:
        out['limitations'].append('No warm RONI values in either year of paired results. No inference about El Niño.')
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False, allow_nan=False)+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--refresh-local', action='store_true')
    main(parser.parse_args().refresh_local)
