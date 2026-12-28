"""AlgaDoc #12. Read pinned DAERA result tables and verify waterbody identities against NIEA."""
from pathlib import Path
from datetime import datetime
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import numpy as np
import io, csv, json, runpy, re, sys
from shapely.geometry import shape, box
from shapely import transform

R = Path(__file__).resolve().parent
A = runpy.run_path(str(R / 'AlgaDoc-toxin-fetch.py'))
raw = A['raw']
LICENSE = 'https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/'
PIN = {
    'ni-2023.pdf':'a7df1ce9c93460ced7dc898676c273ce8b38fa3bffebab241dc201975e75fb37',
    'ni-2024.pdf':'20ff1134e19ef6994d9de504ac1f10607766d5ce0ed6f7f522723679671c5a94',
    'ni-2025.pdf':'a6f1d2b65d0a4cae72f4d45085bcb5a0617b96732dae69a9d61c3f21d662773b',
    'ni-wfd.geojson':'0fcd59782f6d24bcccea9a39db8d266c169ed745037ed0ce55c26004b7873ed9',
    'ni-hydro.geojson':'95a2afd03bfe095ee7f19cfea0ef928f1cd88578d1df81fb20134a3860a0e957',
}
NEAGH = 'Lough Neagh'
BEG = 'Lough Beg'
REA = 'Rea’s Wood'
# DAERA 2023 p.12 Fig. 2 and pp.13–14 Table 5. Never infer a site coordinate.
SITES = {k:NEAGH for k in [REA, 'Cranfield Slipway', 'Gawleys Gate', 'Lough Neagh Open Water',
                           'South Lennymore Bay', 'Oxford Island', 'Ballyronan']}
SITES.update({'Newferry Quay Lough Beg':BEG, 'Toome Canal':''})

def verify_sources():
    src = {r['key']:r for r in A['records']() if r['key'] in PIN and r.get('status') == 200}
    for k,h in PIN.items():
        if sha256(raw(k).read_bytes()).hexdigest() != h or src[k]['sha256'] != h:
            raise ValueError('Changed source requires review: ' + k)
    assert 'nationalarchives.gov.uk/doc/open-government-licence/version/3/' in raw('ni-license.html').read_text()
    # A fresh download cannot move the date on which this release was first seen.
    # Use the archived retrieval metadata only for byte-identical public sources.
    frozen=R/'AlgaDoc-audit.json'
    if frozen.exists():
        release=json.loads(frozen.read_bytes())['inputs']
        for k,h in PIN.items():
            if release[k]['sha256']!=h or release[k]['url']!=src[k]['url']:
                raise ValueError('Unverified archived source')
        return release
    return src

def polygons():
    def read(k, count):
        d = json.loads(raw('ni-'+k+'.geojson').read_bytes())
        assert len(d['features']) == count and not d.get('exceededTransferLimit')
        for f in d['features']:
            g = shape(f['geometry'])
            assert g.is_valid and g.geom_type in ('Polygon','MultiPolygon') and g.area > 0
            # Spherical cylindrical equal-area, a constant factor cancels in ratios.
            yield f['properties'], g, transform(g,lambda xy:np.column_stack((np.radians(xy[:,0]),np.sin(np.radians(xy[:,1])))))
    wfd, hydro = list(read('wfd',5)), list(read('hydro',11))
    links = {}
    for name, code, hylak_id in [(NEAGH,'UKGBNI3NB0032',1180),(BEG,'UKGBNI3NB0035',162603)]:
        (props,g,a), = [v for v in wfd if v[0]['namespace']==name]
        assert props['localId']==code and props['spZoneType']=='lakeWaterBody'
        assert box(-6.8,54.4,-6.1,54.89).contains(g)
        (h,_,b), = [v for v in hydro if v[2].intersection(a).area>0]
        assert h['Country']=='United Kingdom' and h['Hylak_id']==hylak_id
        inter=a.intersection(b).area
        iou=inter/a.union(b).area
        assert iou>0.7
        links[name]=dict(wfd_id=code,hylak_id=str(hylak_id),hydro_name=h['Lake_name'].strip(),
                         intersection_over_union=round(iou,6),fraction_of_wfd=round(inter/a.area,6),
                         fraction_of_hydro=round(inter/b.area,6),intersecting_hydro_polygons=1)
    return links

def compact(s):
    return re.sub(r'[\s-]', '', s).replace('μ','µ')

def tables():
    for y,table,page,n in [(2023,2,11,8),(2023,5,13,8),(2023,5,14,8),(2024,1,12,24),(2025,1,10,31)]:
        p=json.loads(raw(f'pages-{y}.json').read_bytes())[page-1]
        if table==1:
            assert 'Table 1' in p and REA in p and 'belowthelimitofreporting(<1µg/L)' in compact(p)
            body=p.split('Date Biovolume')[1]
            head='Totalintracellularmicrocystin(µg/L)Totalextracellularmicrocystin(µg/L)IntracellularmicrocystinLR(µg/L)ExtracellularmicrocystinLR(µg/L)Alertlevel'
            assert head in compact(body)
        elif page==14:
            body=p.split('Coastal sites')[0]
        else:
            assert 'limitofreporting(whichis1µg/L)' in compact(p)
            if table==2:
                assert 'highest likely result' in p and 'still present' in p and REA in p
            else:
                assert 'deliberately targeted' in p
            body=p.split(f'Table {table}. Cyanotoxin results')[1].split('The WHO guideline')[0]
            assert 'Intracellularmicrocystin(µg/L)Extracellularmicrocystin(µg/L)Totalmicrocystin(µg/L)' in compact(body)
        rows=re.split(r'(?m)^(?=\d\d/\d\d/\d{2,4} )',body)[1:]
        assert len(rows)==n, (y,page,len(rows))
        for idx,row in enumerate(rows,1):
            cells=row.split()
            day=datetime.strptime(cells[0],'%d/%m/%Y' if y==2023 else '%d/%m/%y').date()
            assert day.year==y
            if table==1:
                assert len(cells)==7 and cells[-1] in ('Red','Amber','Green')
                name,values=REA,cells[2:6]
            else:
                if table==2: assert len(cells)==4
                name,values=(REA if table==2 else ' '.join(cells[1:-3])),cells[-3:]
            yield y,table,page,idx,day.isoformat(),name,values

def extract(links,src):
    seen={}
    for y,table,page,idx,day,name,values in tables():
        site=re.sub(r' (?:rep [12]|control)$','',name)
        lake=SITES[site]
        link=links.get(lake,{})
        is_rep=name.endswith(' rep 2')
        if is_rep: assert seen[(site,day)]==values
        if name.endswith(' rep 1'): seen[(site,day)]=values
        ref=src[f'ni-{y}.pdf']
        cols=[('microcystins','intracellular'),('microcystins','extracellular')]
        cols+=([('microcystins','combined_reported')] if y==2023 else
               [('microcystin-LR','intracellular'),('microcystin-LR','extracellular')])
        for col,((analyte,fraction),cell) in enumerate(zip(cols,values,strict=True),1):
            assert re.fullmatch(r'<LOR|\d{1,3}(?:,\d{3})*(?:\.\d+)?',cell)
            lt=cell=='<LOR'
            zero=cell=='0'
            value='' if lt or zero else cell.replace(',','')
            assert not value or Decimal(value)>=1
            skip=('reported_total' if fraction=='combined_reported' else
                  'canal' if not lake else 'control' if name.endswith(' control') else
                  'repeat' if is_rep else 'zero_below_lor' if zero else '')
            uid=f'NI-{y}-t{table}-p{page}-r{idx}-c{col}'
            yield dict(uid=uid,day=day,country='United Kingdom',region='Northern Ireland',
                       lake=lake,hylak_id=link.get('hylak_id',''),wfd_id=link.get('wfd_id',''),
                       station=site,station_raw=name,lat='',lon='',sample_time='',depth_m='',
                       scope='site_sample',spatial_evidence='named_lake_wfd_polygon_overlap' if lake else 'unlinked',
                       verified_sample_point='0',pixel_eligible='0',matrix='ambient_water',
                       sampling='targeted_visible_scum_or_discoloration' if table==5 else 'bathing_water_monitoring',
                       laboratory='external_laboratory_England' if y==2023 else 'CEFAS Technology Ltd',
                       method='laboratory_analysis_technique_unspecified',
                       analyte=analyte,fraction=fraction,unit='µg/L',raw_result=cell,
                       reported_number=value,qualifier='lt_lor' if lt else 'printed_zero' if zero else 'numeric',
                       reporting_limit='1',detection_limit='',quantification_limit='',
                       statistic='uncertainty_upper' if table==2 else 'unspecified' if table==5 else
                                 'actual_result' if y==2024 else 'reported_result',
                       below_lor_note='presence_indicated_by_table_caption' if lt and table==2 else '',
                       coverage_eligible=str(int(not skip)),excluded_reason=skip,
                       source='DAERA Northern Ireland',report_year=str(y),table=str(table),page=str(page),
                       source_url=ref['url'],license='OGL-3.0',license_url=LICENSE,
                       hydro_license="CC-BY-4.0" if lake else "",
                       available_utc='',observed_by_utc=ref['fetched_utc'])

def csv_bytes(rows):
    out=io.StringIO(newline='')
    w=csv.DictWriter(out,fieldnames=list(rows[0]),lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    return out.getvalue().encode()

def stats(rows):
    return dict(fields=len(rows),site_days=len(set((r['station'],r['day']) for r in rows)),
                lake_days=len(set((r['hylak_id'],r['day']) for r in rows)),
                days=len(set(r['day'] for r in rows)),stations=len(set(r['station'] for r in rows)),
                first=min(r['day'] for r in rows),last=max(r['day'] for r in rows),
                by_qualifier=Counter(r['qualifier'] for r in rows),
                numeric_by_statistic=Counter(r['statistic'] for r in rows if r['reported_number']))

def build():
    sources=verify_sources()
    links=polygons()
    allrows=list(extract(links,sources))
    accepted=[r for r in allrows if r['coverage_eligible']=='1']
    excluded=[r for r in allrows if r['coverage_eligible']=='0']
    assert len(accepted)==259 and len(excluded)==33
    assert len({(r['station'],r['day'],r['analyte'],r['fraction']) for r in accepted})==len(accepted)
    assert stats(accepted)['site_days']==75
    files={'AlgaDoc-results.csv':csv_bytes(accepted),'AlgaDoc-excluded.csv':csv_bytes(excluded)}
    summary=dict(format_version=1,
                 attribution=['DAERA Northern Ireland and NIEA. Contains public sector information licensed under the Open Government Licence v3.0.',
                              'HydroLAKES, Messager et al. (2016), https://doi.org/10.1038/ncomms13603, CC BY 4.0. Polygon intersections calculated by AlgaDoc.'],
                 license_urls=[LICENSE,'https://creativecommons.org/licenses/by/4.0/'],
                 source_table_rows=len(list(tables())),source_fields=len(allrows),
                 waterbody_links=links,accepted=stats(accepted),
                 by_lake={lake:stats([r for r in accepted if r['lake']==lake]) for lake in links},
                 by_year={y:stats([r for r in accepted if r['report_year']==y]) for y in ('2023','2024','2025')},
                 excluded=Counter(r['excluded_reason'] for r in excluded),inputs=sources,
                 sha256={k:sha256(v).hexdigest() for k,v in files.items()})
    files['AlgaDoc-audit.json']=(json.dumps(summary,indent=2,ensure_ascii=False,sort_keys=True)+'\n').encode()
    return files

if __name__=='__main__':
    if not __debug__: raise RuntimeError('Run with assertions enabled')
    for k,v in build().items():
        path=R/k
        if sys.argv[1:]==['--write']:
            tmp=path.with_suffix('.tmp')
            tmp.write_bytes(v)
            tmp.replace(path)
        if not path.is_file() or path.read_bytes()!=v: raise ValueError(k)
        print(k,len(v),sha256(v).hexdigest())
