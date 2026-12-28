"""AlgaDoc #12 adapter. The only callable emitting ledger arguments is coverage()."""
from datetime import datetime, date
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo
import csv, json, io

ROOT = Path(__file__).resolve().parent

def rows(*, history=False, as_of=None):
    """Explicit history export or as-of filter using recorded retrieval and local sample day."""
    if history is not True and history is not False:
        raise ValueError('history must be a boolean')
    if history == (as_of is not None):
        raise ValueError('Use history=True or as_of=aware_datetime')
    if not history:
        if not isinstance(as_of,datetime) or as_of.utcoffset() is None:
            raise ValueError('An explicit timezone is required')
        day = as_of.astimezone(ZoneInfo('Europe/London')).date()
    meta=json.loads((ROOT/'AlgaDoc-audit.json').read_bytes())
    path=ROOT/'AlgaDoc-results.csv'
    b=path.read_bytes()
    if sha256(b).hexdigest()!=meta['sha256'][path.name] or meta['format_version']!=1:
        raise ValueError('Results and manifest mismatch')
    output=[]
    seen=set()
    for r in csv.DictReader(io.StringIO(b.decode())):
        key=tuple(r[k] for k in ('hylak_id','station','day','analyte','fraction'))
        if (key in seen or r['coverage_eligible']!='1' or r['excluded_reason']
            or r['pixel_eligible']!='0' or r['scope']!='site_sample'
            or r['hylak_id']!=meta['waterbody_links'][r['lake']]['hylak_id']):
            raise ValueError(r['uid'])
        seen.add(key)
        sample_day=date.fromisoformat(r['day'])
        doc=meta['inputs'][f"ni-{r['report_year']}.pdf"]
        if doc['url']!=r['source_url'] or doc['fetched_utc']!=r['observed_by_utc']:
            raise ValueError('Source mismatch')
        if not history and (sample_day>=day or datetime.fromisoformat(r['observed_by_utc'])>as_of):
            continue
        output.append(r)
    if len(seen)!=259:
        raise ValueError('Incomplete release')
    return output

def coverage(**kwargs):
    """One field per analyte and fraction, including censored results. Use add(*args) once."""
    for r in rows(**kwargs):
        kind='site microcystin fields · '+('below reporting limit' if r['qualifier']=='lt_lor' else r['statistic'])
        yield (12,r['source'],kind,1,r['day'],r['day'],r['hylak_id'],r['country'],r['station'])
