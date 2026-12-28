"""Read-only field import. History never silently enters live features."""
from pathlib import Path
import csv,io,gzip,json,hashlib,datetime as dt
ROOT=Path(__file__).resolve().parent
def read(name):
    p=ROOT/('AlgaDoc-'+name)
    data=p.read_bytes()
    manifest=json.loads((ROOT/'AlgaDoc-audit.json').read_bytes())
    if hashlib.sha256(data).hexdigest()!=manifest['sha256'][name]:
        raise ValueError('Snapshot mismatch, retry after update')
    return csv.DictReader(io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(data)),encoding='utf-8'))
def visible(r,at):
    if at.tzinfo is None:raise ValueError('timezone required')
    if r['date']>=str(at.astimezone(dt.timezone.utc).date()):return False
    # Publication is usually unknown. A retrieval only proves availability from that moment.
    known=[dt.datetime.fromisoformat(r[k]) for k in ('available_utc','observed_by_utc') if r.get(k)]
    return bool(known) and all(t.tzinfo is not None for t in known) and min(known)<=at
def samples(*,history=False,at=None,lake=None,metric=None):
    if bool(history)==(at is not None):raise ValueError('choose history=True OR at=aware datetime')
    if at is not None and at.tzinfo is None:raise ValueError('timezone required')
    for r in read('field.csv.gz'):
        if not r['hylak_id'].isdigit() or r['spatial_status']!='within':raise ValueError('unlinked')
        if lake is not None and r['hylak_id']!=str(lake):continue
        if metric is not None and r['metric']!=metric:continue
        if history or visible(r,at):yield r
