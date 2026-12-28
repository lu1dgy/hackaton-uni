"""Offline checks for the AlgaDoc CLMS catalogue. Does not import any model code."""
from pathlib import Path
from hashlib import sha256
from datetime import datetime, timezone
from collections import Counter,defaultdict
import calendar,csv,json,sys

ROOT=Path(__file__).resolve().parent
def at(rows,when):
    """Catalogue as-of filter. Conservative even when a file was republished later."""
    if not isinstance(when,datetime) or when.utcoffset() is None:raise ValueError('Specify a timezone')
    return [r for r in rows if all(datetime.fromisoformat(r[k])<=when for k in ('period_end_utc','published_utc','modified_utc'))]

def check():
    summary=json.loads((ROOT/'AlgaDoc-audit.json').read_bytes())
    assert summary['measured_rows']==0 and not summary['confirmed_lake_ids']
    assert [a['status'] for a in summary['anonymous_access']]==[401]*4
    for k,h in summary['sha256'].items():assert sha256((ROOT/k).read_bytes()).hexdigest()==h
    products=list(csv.DictReader((ROOT/'AlgaDoc-products.csv').open()))
    assets=list(csv.DictReader((ROOT/'AlgaDoc-assets.csv').open()))
    ids={x['product_id']:x for x in products}
    assert len(products)==len(ids)==603
    assert len(assets)==len({(a['product_id'],a['band'])for a in assets})
    assert len({a['https_oidc'] for a in assets})==len(assets)
    bands=defaultdict(set)
    for a in assets:
        p=ids[a['product_id']]
        assert p['format']=='cog' and int(a['bytes'])>0
        assert a['s3'].startswith(p['s3']+'/') and a['s3'].endswith('.tiff')
        assert a['https_oidc'].startswith('https://download.dataspace.copernicus.eu/odata/v1/Products('+a['product_id']+')/')
        assert a['https_oidc'].endswith('Nodes('+a['s3'].split('/')[-1]+')/$value')
        bands[p['product_id']].add(a['band'])
    assert len(bands)==301
    for x in products:
        start,end,pub,mod=(datetime.fromisoformat(x[k]) for k in ('period_start_utc','period_end_utc','published_utc','modified_utc'))
        assert start<end<pub<=mod
        assert (start.year,start.month)==(end.year,end.month)
        assert end.day=={1:10,11:20,21:calendar.monthrange(start.year,start.month)[1]}[start.day]
        assert x['resolution_m']=={'MSI':'100','OLCI':'300'}[x['sensor']]
        if x['format']!='cog':continue
        b=bands[x['product_id']]
        assert {'tmean','nobs','fobs','lobs'}<=b
        assert ('chlamean'in b)==('qflag'in b)==x['version'].startswith('v2.')
        assert ('chlaunc'in b)==(x['sensor']=='OLCI' and 'chlamean'in b)
    for res in ('100','300'):
        pp=[x for x in products if x['resolution_m']==res and x['format']=='cog']
        starts={x['period_start_utc'][:10] for x in pp}
        assert Counter(s[:4] for s in starts)=={'2023':36,'2024':36,'2025':36,'2026':35}
        v2=[x for x in pp if x['version'].startswith('v2.')]
        assert len(v2)==83 and len({x['period_start_utc'] for x in v2})==83
        assert min(x['period_start_utc'][:10]for x in v2)=='2024-09-01'
        assert max(x['period_end_utc'][:10]for x in v2)=='2026-12-20'
        assert len(pp)-len(starts)=={'100':9,'300':6}[res]
    repeat=Counter((r['dataset'],r['period_start_utc'][:10],r['format'])for r in products)
    assert [(k,n) for k,n in repeat.items() if n>1]==[(('lwq-nrt_global_100m_10daily_v2','2026-02-21','nc'),2)]
    assert len(at(products,datetime(2026,12,28,tzinfo=timezone.utc)))==len(products)
    assert not any(r['period_start_utc'].startswith('2026-12-11')for r in at(products,datetime(2026,12,22,tzinfo=timezone.utc)))
    try:at(products,datetime(2026,12,28))
    except ValueError:pass
    else:raise AssertionError('missing UTC offset')
    if '--sources' in sys.argv:
        cache=Path.home()/'.cache/algadoc/parallel/AlgaDoc-CLMS'
        for k,r in summary['sources'].items():
            f=cache/('AlgaDoc-'+k)
            assert sha256(f.read_bytes()).hexdigest()==r['sha256']
            if k.endswith(('-cog.txt','-nc.txt')):
                src=list(csv.DictReader(f.open(),delimiter=';'))
                assert max(s['content_date_end'][:10]for s in src)=='2026-09-20'
                assert sum(s['id']not in ids for s in src)==(38 if '-100-'in k else 0)
        print('Verified 36 cached metadata sources. Auxiliary CSV metadata has 76 stale IDs.')
    print('OK: 603 products, 301 COGs, 143 distinct periods per resolution, 83 v2 periods, 0 observations.')
if __name__=='__main__':
    if not __debug__:raise RuntimeError('Run with assertions enabled')
    check()
