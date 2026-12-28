"""Rebuild the AlgaDoc Field Atlas weather panel offline.

From the project root: python3 -m modules.weather.history.build_atlas
Source windows from fd0104035e41a96a95f740c69986bc295edac47f.
This compact adaptation credits ECMWF ERA5 via Open-Meteo (CC BY 4.0)
and Kinneret Limnological Laboratory, IOLR (2024, CC BY-SA 4.0).
The derived file is available under CC BY-SA 4.0. See README_RU.md.
"""
import csv
import gzip
import json
from datetime import date, timedelta
from pathlib import Path

from .core import SITE, WINDOWS

HERE = Path(__file__).resolve().parent
OUTPUT = HERE.parents[2] / 'design/globe/assets/AlgaDoc-weather-history.json'
COLUMNS = ('mean_air_temp_c', 'mean_wind_m_s', 'sum_precip_mm',
           'mean_shortwave_w_m2', 'mean_wind_from_deg')
FIELDS = ('air_temp_c', 'wind_m_s', 'precip_mm', 'shortwave_w_m2', 'wind_from_deg')


def build():
    data = HERE / 'data'
    manifest = json.loads((data / 'extended/AlgaDoc-weather-manifest.json').read_text())
    cells = {(r['cell_lat'], r['cell_lon']) for r in manifest['requests']}
    if manifest['site'] != SITE or len(cells) != 1 or manifest['source_type'] != 'reanalysis':
        raise ValueError('Unexpected site, grid cell or source')
    # Each date has three windows. Five fields per window followed by four
    # deviations. The seasonal reference repeats across dates in the same month.
    rows, references, gaps = {}, {}, {}
    path = data / 'extended-all/AlgaDoc-weather-windows.csv.gz'
    with gzip.open(path, 'rt', encoding='utf-8-sig', newline='') as file:
        for r in csv.DictReader(file):
            day = r['event']
            hours = int(r['window_hours'])
            start = date.fromisoformat(day) - timedelta(hours=hours)
            if (r['site_id'] != SITE['site_id'] or r['event_source'] != 'IOLR'
                    or r['cutoff_utc'] != day + 'T00:00:00Z'
                    or r['window_start_utc'] != f'{start}T00:00:00Z'
                    or hours not in WINDOWS or hours in rows.get(day, {})):
                raise ValueError(f'Unexpected window {day} / {hours}')

            def value(key):
                return round(float(r[key]), 6) if r[key] else None

            counts = [int(r[f + '_filled_hours']) for f in FIELDS]
            values = [value(key) for key in COLUMNS]
            deltas = [value(k + '_deviation') for k in COLUMNS[:4]]
            years = [int(r[k + '_prior_years']) for k in COLUMNS[:4]]
            medians = [value(k + '_prior_month_median') for k in COLUMNS[:4]]
            for i, (avg, delta, ref, years_used) in enumerate(zip(values, deltas, medians, years)):
                if (counts[i] != hours and avg is not None
                        or (years_used == 0) != (ref is None)
                        or (ref is None or avg is None) != (delta is None)
                        or delta is not None and abs(avg - ref - delta) > .000002):
                    raise ValueError(f'Invalid comparison {day} / {hours} / {COLUMNS[i]}')
            if r['quality'] != 'complete' or r['direction_quality'] != 'defined' or min(counts) < hours:
                gaps[f'{day}/{hours}'] = [counts, r['direction_quality']]
            rows.setdefault(day, {})[hours] = values + deltas
            by_month = references.setdefault(day[:7], {})
            if by_month.setdefault(hours, years + medians) != years + medians:
                raise ValueError(f'Inconsistent monthly reference {day} / {hours}')

    def pack(groups):
        return {key: [windows[h] for h in WINDOWS] for key, windows in sorted(groups.items())}

    summary = json.loads(path.with_name('AlgaDoc-weather-windows-summary.json').read_text())
    if len(rows) != summary['iolr_dates'] or len(rows)*len(WINDOWS) != summary['windows']:
        raise ValueError('Date count differs from the IOLR archive')
    return {
        'site': SITE, 'cell': cells.pop(), 'windows': WINDOWS, 'columns': COLUMNS,
        'kind': 'ERA5 reanalysis', 'retrieved': max(r['retrieved_at'] for r in manifest['requests']),
        'sources': [
            'ECMWF ERA5 via Open-Meteo (CC BY 4.0) https://open-meteo.com/en/docs/historical-weather-api',
            'IOLR, Kinneret Limnological Laboratory (2024) https://doi.org/10.5281/zenodo.11207098',
        ],
        'license': 'AlgaDoc adaptation CC BY-SA 4.0 https://creativecommons.org/licenses/by-sa/4.0/',
        'rows': pack(rows), 'references': pack(references), 'gaps': gaps,
    }


if __name__ == '__main__':
    payload = build()
    OUTPUT.write_text(json.dumps(payload, separators=(',', ':'), allow_nan=False) + '\n', encoding='utf-8')
    print(f'{OUTPUT.name}: {len(payload["rows"])} dates, {len(payload["gaps"])} gaps')
