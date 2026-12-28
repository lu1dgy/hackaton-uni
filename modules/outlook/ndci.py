"""Dated Sentinel-2 comparisons. Independent of the chlorophyll forecast and alerts."""
import datetime as dt
import math
from collections import defaultdict
from statistics import median

UTC = dt.timezone.utc
MAX_AGE = 21
WINDOW = 45
MIN_DAYS = 2
RISE = 0.05


def as_utc(value):
    """An unzoned time or a date alone cannot establish the time of receipt."""
    try:
        stamp = value if isinstance(value, dt.datetime) else dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
        return stamp.astimezone(UTC) if stamp.utcoffset() is not None else None
    except (ValueError, TypeError, AttributeError, OverflowError):
        return None


def _comparison(days, issue):
    """One value per UTC day. Anchor the window on the last observation, not the issue."""
    if not days:
        return dict(status='no_available_days', days=0)
    last = max(days)
    age = (issue-last).days
    prior = sorted(d for d in days if 0 < (last-d).days <= WINDOW)
    result = dict(days=len(days), day=str(last), ndci=days[last], age_days=age,
                  prior_days=len(prior), prior_dates=list(map(str, prior)))
    if age > MAX_AGE:
        return dict(result, status='stale')
    if len(prior) < MIN_DAYS:
        return dict(result, status='insufficient_history')
    baseline = median(days[d] for d in prior)
    change = round(days[last]-baseline, 8)
    return dict(result, status='ok', prior_median=round(baseline, 8), delta=change, flag=change >= RISE)


def station_comparison(samples, cutoff):
    """Never let a late scene affect the daily median of an earlier issue."""
    grouped = defaultdict(list)
    for observed, available, value in samples:
        t, received = as_utc(observed), as_utc(available)
        if not t or not received or not (t < cutoff and t <= received <= cutoff):
            continue
        if isinstance(value, (float, int)) and math.isfinite(value) and -1 <= value <= 1:
            grouped[t.date()].append((value, received))
    result = _comparison({d: median(v for v, _ in rows) for d, rows in grouped.items()}, cutoff.date())
    if grouped:
        used = [dt.date.fromisoformat(d) for d in [result['day'], *result['prior_dates']]]
        result['available_at'] = max(stamp for d in used for _, stamp in grouped[d]).isoformat()
    return result


def lake_comparison(history, archive_date, spatial, cutoff, replay):
    """Compare daily medians of the observed water area. This is not a fixed pixel series.

    A dated archive proves possession by the end of that UTC day. It is usable
    for a current display on that date, but not for a replay at its start.
    A catalogue timestamp alone never proves receipt by AlgaDoc.
    """
    days = {}
    issue = cutoff.date()

    def add(row, value, receipt):
        try:
            observed = dt.date.fromisoformat(row['date'])
            cover = float(row['coverage'])
            value = float(value)
        except (ValueError, KeyError, TypeError):
            return
        if observed >= issue or not (.1 <= cover <= 1 and -1 <= value <= 1) or row.get('cells', 0) < 20:
            return
        if 'available_at' in row:
            received = as_utc(row['available_at'])
            if received is None or received > cutoff or received.date() < observed:
                return
            bound = received.date()
        else:
            try:
                bound = dt.date.fromisoformat(receipt)
            except (ValueError, TypeError):
                return
            if bound < observed or bound > issue or (replay and bound == issue):
                return
        published = as_utc(row.get('catalog_created'))
        if published and (published > cutoff or published.date() > bound):
            return
        days[observed] = (value, cover, bound)

    # A coarser copy of the same scene in a map must never bypass a rejected
    # primary record, including one that was not yet available at the cutoff.
    archived = (history or {}).get('days', [])
    primary_dates = {r['date'] for r in archived}
    for row in archived:
        add(row, row.get('ndci_median'), archive_date)
    if spatial and spatial.get('sensor') == 'Sentinel-2 L2A':
        for row in spatial.get('optical', []):
            values = row.get('p10_p50_p90') or []
            if row.get('date') not in primary_dates and len(values) == 3:
                add(row, values[1], spatial.get('optical_retrieved', spatial.get('retrieved')))
    result = _comparison({d: v[0] for d, v in days.items()}, issue)
    if days:
        used = [dt.date.fromisoformat(d) for d in [result['day'], *result['prior_dates']]]
        result.update(coverage=days[max(days)][1], min_coverage=min(days[d][1] for d in used),
                      held_by_date=str(max(days[d][2] for d in used)))
    return result


def review(lake_id, issued, points, history=None, archive_date=None, spatial=None, replay=False):
    """Return one lake series and independent station series, never a combined alert."""
    cutoff = dt.datetime.combine(dt.date.fromisoformat(issued), dt.time(), UTC)
    stations = []
    for point in points.values():
        if point['lake_id'] != lake_id:
            continue
        comparison = station_comparison(point['samples'], cutoff)
        station = dict(site=point['site'], comparison=comparison)
        if not replay and point['issued'] <= issued:
            station.update(validated_on=point['issued'], validation=point['validation'],
                           simulated_weekly=point['simulated_weekly'],
                           weekly=point['weekly'] if point['issued'] == issued else [])
        stations.append(station)
    if history and history['hydrolakes'] != lake_id:
        raise ValueError('Optical history belongs to another lake')
    if not (history or stations or (spatial or {}).get('optical')):
        return None
    stations.sort(key=lambda r: (r['comparison']['status'] != 'ok', -r['comparison']['days']))
    result = dict(issued=issued, source='Copernicus Sentinel-2 L2A', model_input=False,
                  stations=stations, window_days=WINDOW, min_days=MIN_DAYS,
                  max_age_days=MAX_AGE, threshold=RISE)
    if history or (spatial or {}).get('optical'):
        result['lake'] = lake_comparison(history, archive_date, spatial, cutoff, replay)
    return result


def attach(record, points, history, archive_date, spatial=None):
    """Attach the same diagnostics to API records and portable examples."""
    data = review(record['lake_id'], record['issued'], points, history, archive_date, spatial, record.get('replay', False))
    record.pop('station_ndci', None)
    record.pop('ndci_review', None)
    if data:
        record['ndci_review'] = data
        # Compatibility for clients that only show one station, without exporting the raw history.
        if data['stations'] and not record.get('replay'):
            best = data['stations'][0]
            c = best['comparison']
            if c['days']:
                record['station_ndci'] = dict(site=best['site'], days=c['days'], last=c['day'],
                                              last_ndci=c['ndci'], issued=record['issued'], weekly=best.get('weekly', []))
