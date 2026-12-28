"""AlgaDoc lake-specific RONI effects. Keep provisional readings and scenarios out of decisions."""
import datetime as dt
import math
from functools import lru_cache

from .enso_index import index
from .sources import DATA

LAG = 5
CCI = 'Lakes_cci'
GLCD = 'GLCD250-MOD'
SCENARIOS = {'neutral': 0., 'warm': 2., 'cold': -1.}


def centre(date):
    """A fixed lag also covers the beginning of each UTC month before NOAA's update."""
    year, month = map(int, date[:7].split('-'))
    y, m = divmod(year * 12 + month - 1 - LAG, 12)
    return f'{y:04}-{m+1:02}'


def signal(date, live=False, replay=False):
    data = index(live=live and not replay)
    month = centre(date)
    values = data['values']
    latest = max(values, default=None)
    preview = None
    if not replay and latest and latest > month:
        preview = dict(month=latest, value=values[latest])
    return dict(source=data['source'], dataset=data['dataset'], retrieved=data['retrieved'],
                month=month, value=values.get(month), lag_months=LAG, latest=preview)


def adjusted(p, slope, x):
    if p == 0 or p == 1:
        return p
    return round(p / (p + (1-p) * math.exp(-slope*x)), 5)


def model_key(product, lead):
    return product + '/' + str(lead)


@lru_cache(maxsize=1)
def models():
    import gzip, json
    try:
        payload = json.loads(gzip.decompress((DATA/'AlgaDoc-enso-models.json.gz').read_bytes()))
        if payload['lag_months'] == LAG and payload['schema'] == 'AlgaDoc-enso/1':
            return payload['models']
    except (OSError, EOFError, ValueError, KeyError, TypeError):
        pass
    return {}


def comparison(w, current, fit, weather):
    """Return a sensitivity estimate on the current baseline. Only validated modes may replace it."""
    baseline = w.get('probability')
    report = dict(status='no_forecast', baseline=baseline, candidate=None, applied=False,
                  scenarios=dict.fromkeys(SCENARIOS), support=None, validation=None, weather=weather)
    if baseline is None or w['status'] != 'ok':
        return report
    if not fit or fit['p80'] != w.get('p80'):
        return dict(report, status='no_history')
    mid = dt.date.fromisoformat(w['start']) + dt.timedelta(days=3)
    slope = fit['slopes'][(mid.month-1)//3]
    support = fit['support']
    def scenario(x):
        if x is not None and support['min'] <= x <= support['max']:
            return adjusted(baseline, slope, x)
        return None
    candidate = scenario(current)
    report.update(support=support, screen=fit['screen'], validation=fit['validation'], candidate=candidate,
                  scenarios={k: scenario(x) for k,x in SCENARIOS.items()}, slope=slope)
    if current is None:
        return dict(report, status='no_index')
    if candidate is None:
        return dict(report, status='outside_range')
    applied = (w['mode'] == 'season' and fit['enabled'] and baseline == w.get('rolling_baseline')
               and candidate != baseline)
    return dict(report, status='applied' if applied else 'experimental', applied=applied)


def attach(result, live=False):
    from .enso_weather import context
    i, date = result['lake_id'], result['issued']
    replay = result.get('replay', False)
    current = result['enso'] = signal(date, live, replay)
    for w in result['windows']:
        if replay:
            # No selection scores or weather summaries from later years in a replay.
            w['enso'] = dict(status='replay', applied=False, baseline=w.get('probability'),
                             candidate=None, scenarios=dict.fromkeys(SCENARIOS),
                             support=None, validation=None, weather=None)
            continue
        key = model_key(w.get('product', CCI), w['lead'])
        fit = models().get(key, {}).get(str(i))
        weather = context(i, date, w['lead'])
        item = w['enso'] = comparison(w, current['value'], fit, weather)
        if item['applied']:
            # Preserve attribution for the uncorrected seasonal benchmark.
            w['season_validation'] = w.pop('validation', None)
            w['season_benchmark'] = w.pop('benchmark', None)
            w.update(probability=item['candidate'], mode='enso', method='Seasonal + NOAA RONI',
                     validation=item['validation'], benchmark=item['validation'], local_test=None)


class Portable:
    """Deduplicate shared POWER cells, without substituting one lake's response for another."""
    def __init__(self):
        self.rows = {}
        self.cells = []
        self.lookup = {}

    def add(self, result, counts):
        row = []
        for w in result['windows']:
            item = w['enso']
            row.append({k:v for k,v in item.items() if k != 'weather'} if w['status']=='ok' else None)
        weather = [w['enso']['weather'] for w in result['windows']]
        grid = tuple(tuple(v['grid']) if v else None for v in weather)
        if grid not in self.lookup:
            self.lookup[grid] = len(self.cells)
            self.cells.append(weather[:1] if weather[0] == weather[1] else weather)
        self.rows[str(result['lake_id'])] = [self.lookup[grid], *row]
        counts['enso_weather_any'] += int(any(v and v.get('air_delta_c') is not None for v in weather))
        counts['enso_candidate_any'] += int(any(v and v['candidate'] is not None for v in row))
        counts['enso_applied_any'] += int(any(v and v['applied'] for v in row))
        for w in result['windows']:
            counts['enso_'+str(w['lead'])+'_'+w['enso']['status']] += 1

    def export(self, date):
        return dict(enso=signal(date), enso_windows=self.rows, enso_cells=self.cells)


def csv_fields(result):
    fields = [result['enso']['month'], result['enso']['value']]
    for w in result['windows']:
        item = w['enso']
        fields.extend([item['status'], item['baseline'], item['candidate']])
    return fields


CSV_HEADER = ['roni_month', 'roni_c', 'enso_status14', 'p14_without_enso', 'p14_enso_scenario',
              'enso_status30', 'p30_without_enso', 'p30_enso_scenario']
