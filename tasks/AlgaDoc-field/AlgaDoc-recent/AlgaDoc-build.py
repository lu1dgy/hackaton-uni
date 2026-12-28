"""Extract station observations for Taiwan. No lake averages, interpolations or inferred sample GPS."""
import csv, gzip, io, runpy, sys, re, json, zipfile
from pathlib import Path
from collections import defaultdict,Counter
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
ROOT=Path(__file__).resolve().parent
A=runpy.run_path(str(ROOT/'AlgaDoc-parse.py'))
raw=A['raw']
HIST='https://wq.moenv.gov.tw/EWQP/zh/ConService/DownLoad/HistoryData.aspx'
META='https://data.gov.tw/dataset/6395'
FILE='tw-history-full.ods'
SOURCES=[FILE,'tw-sites.csv','tw-geo.json','tw-declare.html','tw-license-en.html','tw03-current.csv']
METRICS={18:('chlorophyll','µg/L','Chl_a','葉綠素a','chlorophyll-a, analytical technique not specified'),
         17:('secchi','m','SD','透明度','Secchi disk (MOENV transparency indicator)'),
         21:('turbidity','NTU','TB','濁度','turbidity, analytical technique not specified')}
LAYER={'--':'unspecified','表水':'surface','底水':'bottom','中水':'middle','中上水':'upper middle','中下水':'lower middle'}
def inputs():
    data={r['key']:r for r in A['A']['records']() if r['key'] in SOURCES and r.get('status')==200}
    for k in SOURCES:
        r=data[k].copy()
        if k=='tw-sites.csv':r['url']=META
        if k=='tw03-current.csv':r['url']='https://data.gov.tw/dataset/6345'
        assert sha256(raw(k).read_bytes()).hexdigest()==r['sha256']
        assert 'api_key' not in r['url']
        yield r

def validate_snapshot(rows,sites):
    # This smaller independent delivery is for comparison only.
    snap=list(csv.DictReader(raw('tw03-current.csv').open(encoding='utf-8-sig')))
    lookup={(r[6],r[4].replace('/','-')+' '+r[5],Decimal(r[9])):r for r in rows[8:] if r[-1]=='無'}
    checked=Counter()
    for x in snap:
        for j,(metric,unit,abbr,name,_) in METRICS.items():
            if x['itemengabbreviation']!=abbr or x['itemvalue']=='-':continue
            s=sites[x['siteid']][0]
            assert all(Decimal(s[k])==Decimal(x[k])for k in ['twd97lon','twd97lat'])
            r=lookup[x['siteid'],x['sampledate'],Decimal(x['sampledepth'])]
            assert r[0]==x['damname'] and r[2]==x['sitename']
            assert x['itemname']==name and x['itemunit'].replace('μ','µ')==unit
            assert Decimal(x['itemvalue'])==Decimal(r[j])
            checked[metric]+=1
    return checked

def extract(rows,sites,observed):
    assert rows[1][1]=='水庫' and rows[2][1]=='2025～2026'
    assert rows[6][4:10]==['採樣日期','採樣時間','測站編號','水層','卡爾森指數','採樣深度']
    assert rows[7][1]=='m' and rows[6][-1]=='備註'
    for j,(_,unit,_,name,_) in METRICS.items():
        assert rows[6][j]==name and rows[7][j-8].replace('μ','µ')==unit
    for num,row in enumerate(rows[8:],9):
        assert len(row)==34
        sid=row[6]
        s,hits,margin=sites[sid]
        assert (s['sitename'],s['damname'],s['county'])==(row[2],row[0],row[1])
        if row[-1]!='無':
            assert all(row[j]=='--' for j in (9,17,18,21))
            continue
        assert s['statusofuse']=='啟用'
        assert Decimal(row[9])>0 and row[18]!='--'
        key=hits[0] if hits else ''
        if key: assert margin>5
        day=datetime.strptime(row[4],'%Y/%m/%d').date().isoformat()
        tm=datetime.strptime(row[5],'%H:%M:%S').time().isoformat()
        assert '2025-01-01'<=day<='2026-12-27'
        for j,(metric,unit,abbr,cn,method) in METRICS.items():
            val=row[j]
            if val=='--':continue
            assert re.fullmatch(r'\d+(?:\.\d+)?',val) and Decimal(val)>0
            # Secchi reading is not a water aliquot at a collection depth.
            dep='' if metric=='secchi' else row[9]
            if not dep:assert row[9]=='0.5'
            canonical='|'.join(('TW-MOENV',sid,day,tm,dep,metric))
            yield dict(id=sha256(canonical.encode()).hexdigest()[:24],country='Taiwan',
                source='Taiwan Ministry of Environment · EWQP',source_url=HIST,license='CC BY 4.0',
                source_file=FILE,source_record=f'water-quality row {num} column {j+1}',station='TW:MOENV:'+sid,
                station_kind='station_center_only',site=row[2],lon=s['twd97lon'],lat=s['twd97lat'],radius_m='',
                hylak_id=key,spatial_status='within' if key else 'no_unique_interior',geometry_file='tw-geo.json',
                date=day,time_local=tm,depth_top_m=dep,depth_bottom_m=dep,
                sampling='lake station transparency' if metric=='secchi' else 'water sample, '+LAYER[row[7]]+' layer',
                metric=metric,value=val,unit=unit,method=method,flag='source note 無, reference export',
                uncertainty='',available_utc='',observed_by_utc=observed,
                reservoir_name=row[0],county=row[1],source_layer=row[7],source_station_id=sid,
                station_url=META,station_crs='EPSG:3824',transform='EPSG:3830',
                station_license='Taiwan OGDL-1.0',hydro_license='CC BY 4.0',
                source_parameter=cn,source_unit=rows[7][j-8],timezone='Asia/Taipei',pixel_eligible='0',
                near_shore_50m='1' if key and margin<50 else '0' if key else '',
                source_provider='Taipei Feitsui Reservoir Administration' if row[0]=='翡翠水庫' else 'Taiwan MOENV')
def stats(rr):
    return dict(rows=len(rr),stations=len(set(r['station']for r in rr)),
                lakes=len(set(r['hylak_id']for r in rr if r['hylak_id'])),
                reservoirs=len(set(r['reservoir_name']for r in rr)),
                days=len(set(r['date']for r in rr)),
                lake_days=len(set((r['hylak_id'],r['date'])for r in rr if r['hylak_id'])),
                station_days=len(set((r['station'],r['date'])for r in rr)),
                first=min(r['date']for r in rr),last=max(r['date']for r in rr),
                by_metric=Counter(r['metric']for r in rr),
                chlorophyll_at_0_5m=sum(r['metric']=='chlorophyll'and r['depth_top_m']=='0.5'for r in rr))
def csv_gz(rows):
    s=io.StringIO(newline='')
    w=csv.DictWriter(s,fieldnames=rows[0].keys(),lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    return gzip.compress(s.getvalue().encode(),mtime=0)
def pack(rows):
    groups=defaultdict(list)
    for r in rows:groups[r['hylak_id']].append(r)
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w')as z:
        for k,group in sorted(groups.items()):
            name,=set(r['reservoir_name']for r in group)
            data=json.dumps(dict(name=name,records=group),ensure_ascii=False,separators=(',',':')).encode()
            z.writestr(zipfile.ZipInfo(k),data,compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()
def build():
    src=list(inputs())
    rows=A['load']()
    sites=A['sites']()
    pairs=validate_snapshot(rows,sites)
    allrows=list(extract(rows,sites,src[0]['fetched_utc']))
    assert len(allrows)==len({r['id']for r in allrows})
    good=[r for r in allrows if r['hylak_id']]
    other=[r for r in allrows if not r['hylak_id']]
    assert len(rows)==923 and len(good)==1663
    files={'AlgaDoc-field.csv.gz':csv_gz(good),'AlgaDoc-unlinked.csv.gz':csv_gz(other),
           'AlgaDoc-monitoring-delta.zip':pack(good)}
    report=dict(inputs=src,linked=stats(good),unlinked=stats(other),
      source_rows=len(rows)-8,no_sample=Counter(r[-1]for r in rows[8:]if r[-1]!='無'),
      comparison_matches=pairs,near_shore_rows=sum(r['near_shore_50m']=='1'for r in good),
      by_year={y:stats([r for r in good if r['date'].startswith(y)]) for y in ('2025','2026')},
      by_reservoir={k:stats([r for r in good if r['hylak_id']==k]) for k in sorted(set(r['hylak_id']for r in good))},
      attribution=['Taiwan Ministry of Environment, Environmental Water Quality Information, reservoir monitoring 2025–2026. Feitsui records supplied by Taipei Feitsui Reservoir Administration. CC BY 4.0.',
                   'Taiwan Ministry of Environment 2026, Basic Information of Reservoir Water Quality Monitoring Points WQX_P_08. Taiwan Open Government Data License v1.0.',
                   'HydroLAKES, Messager et al. (2016), https://doi.org/10.1038/ncomms13603, CC BY 4.0. Station joins and unit normalization by AlgaDoc.'],
      sha256={k.removeprefix('AlgaDoc-'):sha256(v).hexdigest()for k,v in files.items()})
    files['AlgaDoc-audit.json']=(json.dumps(report,indent=2,ensure_ascii=False,sort_keys=True)+'\n').encode()
    return files
if __name__=='__main__':
    if not __debug__:raise RuntimeError('Assertions required')
    for fn,data in build().items():
        dest=ROOT/fn
        if '--write'in sys.argv:
            t=dest.with_suffix('.part')
            t.write_bytes(data)
            t.replace(dest)
        assert dest.read_bytes()==data
        print(fn,len(data))
