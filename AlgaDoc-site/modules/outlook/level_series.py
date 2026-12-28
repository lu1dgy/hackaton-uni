"""AlgaDoc stage observations. One reference frame and one source track per forecast.

Offline readers need only AlgaDoc-level-series.json.gz. Rebuild with
python3 -B -m modules.outlook.level_series --refresh
or use --offline with the verified NASA source files under the research cache.
No interpolation or conversion between datums. Observation dates are not release dates.
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from functools import lru_cache
import gzip
import hashlib
import json
import math
from pathlib import Path
import re

from .archive import DATA, day, iso

FILE = DATA/'AlgaDoc-level-series.json.gz'
SCHEMA = 'AlgaDoc-level-series/1'
CACHE = Path.home()/'.cache/algadoc/parallel/AlgaDoc-levels'
WATER_ID = '2de7b543-e13d-4e7e-b4c8-56071bc4d3c8'
GAUGE = 'https://data.gov.il/api/3/action/datastore_search?resource_id='+WATER_ID+'&limit=32000'
ICE_URL = 'https://zenodo.org/records/17567416'
CREDIT = 'Xin Jiang (2025), ICESat-2 reservoir levels, DOI 10.5281/zenodo.17567416, CC BY 4.0. HydroLAKES links by AlgaDoc.'
GWM = 'https://earth.gsfc.nasa.gov/gwm/timeseries/'


@lru_cache(maxsize=1)
def _archive():
    data = json.loads(gzip.decompress(FILE.read_bytes()))
    if data['schema'] != SCHEMA:
        raise ValueError('Unknown AlgaDoc level archive')
    return data['lakes']


def keys():
    """HydroLAKES IDs with at least one dated level."""
    return list(_archive())


def series(key):
    """Observed metres indexed by integer archive.day. Always returns a private copy."""
    tracks = _archive().get(str(key))
    return {d:v for d,v in tracks[0]['rows']} if tracks else {}


def info(key):
    """Metadata for the same single source used by series()."""
    tracks = _archive().get(str(key))
    return dict(tracks[0]['info'], tracks=len(tracks)) if tracks else {}


def provisional_days(key):
    """IGDR/STC provisional observations in the selected track, as archive.day numbers."""
    tracks = _archive().get(str(key))
    return set(tracks[0]['preliminary']) if tracks else set()


def _load(name):
    return json.loads(gzip.decompress((DATA/('AlgaDoc-'+name+'.json.gz')).read_bytes()))


def _track(rows, *, preliminary=(), **meta):
    rows = sorted((int(d),float(v)) for d,v in rows)
    if not rows or len(set(d for d,_ in rows)) != len(rows) or not all(math.isfinite(v) for _,v in rows):
        raise ValueError('Missing, nonfinite or ambiguous water levels')
    meta.update(n=len(rows), first=iso(rows[0][0]), last=iso(rows[-1][0]), last_m=rows[-1][1],
                provisional=rows[-1][0] in preliminary, unit='m', provisional_count=len(preliminary))
    return dict(info=meta, rows=rows, preliminary=sorted(preliminary))


def _gauge(session, cutoff):
    data = _load('gauge')
    # Official CKAN response checked against the entire original packaged series.
    digest = hashlib.sha256((DATA/'AlgaDoc-gauge.json.gz').read_bytes()).hexdigest()
    verified = '2026-12-28' if digest=='a46483421bbb5c31c1dac709f9b7b0da8b44e29a2abdf64fec0f0565d24b3560' else None
    if session:
        response = session.get(GAUGE, timeout=(5,20))
        response.raise_for_status()
        payload = response.json()['result']
        rows = payload['records']
        fresh = {r['Survey_Date'][:10]:float(r['Kinneret_Level']) for r in rows}
        if (len(fresh) != len(rows) or len(rows) != payload['total'] or not data.keys() <= fresh.keys()
                or not all(-230 < m < -190 for m in fresh.values())):
            raise ValueError('Incomplete Israel Water Authority series')
        data = fresh
        verified = cutoff
    return _track(((day(k),v) for k,v in data.items() if k<cutoff),
                  source='Israel Water Authority', url=GAUGE, credit='Israel Water Authority via data.gov.il',
                  track=WATER_ID, datum='Local gauge datum', period_days=1, checked=verified,
                  limitations='Irregular daily readings. Publication times unknown. No inflow measurement.')


def _icesat(archive, cutoff):
    alt = _load('ICESat2')
    for key, entry in _load('insitu').items():
        for code, name, n, start, end, *_ in entry.get('altimetry', []):
            x,y,title,raw = alt[code]
            if title != name or len(raw) != n or raw[0][0] != start or raw[-1][0] != end:
                raise ValueError('ICESat-2 reservoir identity mismatch')
            archive[key].append(_track(((day(k),v) for k,v in raw if k<cutoff),
                source='ICESat-2', track=code, name=name, lat=y, lon=x, url=ICE_URL, credit=CREDIT,
                datum='WGS84', period_days=None, checked=None,
                limitations='Irregular historical passes. One reservoir point within the polygon. Publication times unknown.'))


def _parse(raw, q, cutoff):
    """Extend a verified NASA product in its native EGM2008 column only.

    Ten-day files include overlapping missions on the same pass and reference
    profile. Use the single scheduled mission at each date, never a cross-track
    splice or a correction estimated from another satellite product.
    """
    lines = raw.decode('latin1').splitlines()
    xy = [float(v) for v in lines[2].split(':')[0].split()]
    if xy[1] > 180:
        xy[1] -= 360
    shifts = [float(s.split('=')[1].split()[0]) for s in lines if re.match(r'^c\s+EGM2008\s+=',s)]
    if (lines[0].split()[0] != q['version'] or lines[1].split()[0] != q['target']
            or int(lines[4].split()[0]) != q['pass_no'] or int(lines[5].split()[0]) != q['reference_cycle']
            or xy != [q['lat'], q['lon']] or shifts != [q['offset_egm2008_m']]
            or not any(s.startswith('Column 15:') and 'EGM2008' in s for s in lines)):
        raise ValueError('Changed NASA version, target, pass or vertical reference')
    # Never extrapolate the post-2022 flags to a compromised predecessor.
    # An unreliable J2/J3 tie excludes the earlier side, independently of levels.
    reject = set()
    for note in q['advisories']:
        if 'capture' in note.lower():
            reject.update('JASN'+n for n in ('2','3') if 'J'+n in note)
        if 'J2/J3' in note or 'J3/J2' in note:
            reject.add('JASN2')
    candidates = []
    for line in lines:
        f = line.split()
        if len(f) != 16 or not re.fullmatch('[0-9]{8}',f[2]) or f[2]=='99999999':
            continue
        d = datetime.strptime(f[2], '%Y%m%d').date()
        stamp = d.isoformat()
        if stamp >= cutoff or f[13]!='0' or f[15] not in ('0','1'):
            continue
        if q['freeze']:
            a,b = q['ice_months']
            if not a or not b or (d.month-a)%12 <= (b-a)%12:
                continue
        mission = q['mission']
        if q['period_days'] == 10:
            # The earliest GWM missions lack consistent mode metadata. Use the
            # Jason-2 reference era onward, with a fixed date at each handover.
            mission = 'JASN2' if stamp<'2016-10-01' else 'JASN3' if stamp<'2022-04-01' else 'SEN6A'
        if mission in reject or f[0]!=mission or f[8] not in ('AMR','ECM','RAD') or f[9:11]!=['GIM','ECM']:
            continue
        if mission in ('JASN2','JASN3'):
            if f[11] not in ('0','1','2') or f[12] not in ('0','1','2'):
                continue
        elif f[11] not in ('0','1') or f[12] != ('2' if mission=='SEN6A' else '1'):
            continue
        rel,err,m = map(float,(f[5],f[6],f[14]))
        if not all(math.isfinite(v) for v in (rel,err,m)) or rel==999.99 or m==9999.99:
            continue
        if err<0 or err>.5 or abs(m-rel-shifts[0])>.020001:
            continue
        candidates.append((day(stamp), m, mission, int(f[1]), int(f[15])))
    dates = Counter(d for d,*_ in candidates)
    cycles = Counter((s,c) for _,_,s,c,_ in candidates)
    return sorted(row for row in candidates if dates[row[0]]==cycles[row[2:4]]==1)


def _nasa(q, products, session, cutoff, verified):
    url = q['url']
    if not re.fullmatch(re.escape(GWM)+r'lake\d+\.(10d|27a|27b)\.2\.txt', url):
        raise ValueError('Unexpected NASA product URL')
    if session:
        response = session.get(url, timeout=(4,12))
        response.raise_for_status()
        raw = response.content
    else:
        raw = (CACHE/('AlgaDoc-'+url.rsplit('/',1)[1])).read_bytes()
        if hashlib.sha256(raw).hexdigest() != q['sha256']:
            raise ValueError('Cached NASA checksum changed. Refresh from the official source.')
    records = _parse(raw,q,cutoff)
    if not records or iso(records[-1][0]) < q['rows'][-1][0]:
        raise ValueError('NASA returned a shorter observation history')
    if hashlib.sha256(raw).hexdigest() == q['sha256']:
        known = [(day(r[0]),r[3],q['mission'],r[2],r[6]) for r in q['rows']]
        if [r for r in records if day(products['first_allowed'])<=r[0]<day(products['cutoff_exclusive'])] != known:
            raise ValueError('Unexpected disagreement with the original NASA release')
    missions = sorted({s for _,_,s,_,_ in records})
    return _track(((d,v) for d,v,*_ in records), preliminary=[r[0] for r in records if r[-1]],
                  source='NASA GWM and USDA/FAS', track=url.rsplit('/',1)[1], url=url, credit=products['credit'],
                  datum='EGM2008', period_days=q['period_days'], lat=q['lat'], lon=q['lon'],
                  checked=cutoff if session else verified, missions=missions, version=q['version'],
                  pass_no=q['pass_no'], target=q['target'], sha256=hashlib.sha256(raw).hexdigest(),
                  limitations='Single satellite track. Mission transitions and revisions possible. Publication times unknown. '
                              + ' '.join(q['advisories']))


def _priority(track):
    # No chlorophyll labels or held-out years determine which track is used.
    m = track['info']
    history = sum(d<day('2021-01-01') for d,v in track['rows'])
    return (m['period_days'] is None, history==0, m['period_days'] or 1000, -history, m['track'])


def build(refresh=False):
    import requests
    cutoff = datetime.now(timezone.utc).date().isoformat()
    archive = defaultdict(list)
    session = requests.Session() if refresh else None
    try:
        archive['1414'].append(_gauge(session, cutoff))
        _icesat(archive, cutoff)
        products = _load('levels')
        # All 132 product files matched their recorded SHA-256 values over HTTPS.
        digest = hashlib.sha256((DATA/'AlgaDoc-levels.json.gz').read_bytes()).hexdigest()
        verified = '2026-12-28' if digest=='26773da1232929977d9652e1ea706a32db7d958f11c8c4aebed5023a2cbdf7cc' else None
        for key,lake in products['lakes'].items():
            for q in lake['series']:
                archive[key].append(_nasa(q, products, session, cutoff, verified))
    finally:
        if session:
            session.close()
    lakes = {i:sorted(archive[i], key=_priority) for i in sorted(archive, key=int)}
    obj = dict(schema=SCHEMA, issued=cutoff, selection='Prefer periodic products, then presence before 2021, nominal period, pre-2021 coverage, track ID',
               columns=['day_since_2000_01_01','metres'], lakes=lakes)
    raw = json.dumps(obj,allow_nan=False,ensure_ascii=False,separators=(',',':')).encode()
    FILE.write_bytes(gzip.compress(raw,mtime=0))
    _archive.cache_clear()
    print('Lakes',len(keys()),'tracks',sum(len(v) for v in lakes.values()),
          'days',sum(len(series(i)) for i in keys()),'latest',max(info(i)['last'] for i in keys()))


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--refresh',action='store_true')
    mode.add_argument('--offline',action='store_true')
    build(parser.parse_args().refresh)
