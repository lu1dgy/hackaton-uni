"""Read-only, standalone reader. No imports from the shared project. No model or spatial interpolation."""
from pathlib import Path
import csv,gzip,hashlib,datetime as dt,json
ROOT=Path(__file__).resolve().parent
def cutoff_ok(row,at):
    if at is None or at.tzinfo is None or at.utcoffset() is None:
        raise ValueError('Use a timezone-aware datetime.')
    upper=at.astimezone(dt.timezone.utc)
    # No same-day records. By 12 UTC on the following date, the sampling day
    # has ended even at UTC-12. Station clock and noon placeholders are not used.
    d=dt.date.fromisoformat(row['date'])
    if upper < dt.datetime.combine(d+dt.timedelta(days=1),dt.time(12,tzinfo=dt.timezone.utc)):
        return False
    if not row['observed_by_utc']:return False
    for field in ('observed_by_utc','available_utc'):
        if row[field]:
            t=dt.datetime.fromisoformat(row[field])
            if t.tzinfo is None or t>upper:return False
    return True
def samples(hylak_id=None, *, at=None, history=False, include_bounds=False, root=ROOT):
    """Yield independent station records. Explicit history=True permits retrospective use only."""
    if (at is None) != bool(history):raise ValueError('Specify exactly one of at=... or history=True.')
    if at is not None and (at.tzinfo is None or at.utcoffset() is None):raise ValueError('UTC offset required')
    if hylak_id is not None and (not str(hylak_id).isdigit() or int(hylak_id)<=0):raise ValueError('HydroLAKES ID required')
    root=Path(root)
    manifest=json.loads((root/'AlgaDoc-audit.json').read_text())
    path=root/'AlgaDoc-chemistry.csv.gz'
    with path.open('rb')as data:
        if hashlib.file_digest(data,'sha256').hexdigest()!=manifest['sha256'][path.name]:
            raise ValueError('Chemistry snapshot does not match its manifest.')
        data.seek(0)
        with gzip.open(data,'rt',encoding='utf-8',newline='')as f:
            for r in csv.DictReader(f):
                if not r['hylak_id'].isdigit() or int(r['hylak_id'])<=0:raise ValueError('Unlinked observation')
                if hylak_id is not None and r['hylak_id']!=str(hylak_id):continue
                if r['qualifier']!='eq' and not include_bounds:continue
                if not history and not cutoff_ok(r,at):continue
                yield r
