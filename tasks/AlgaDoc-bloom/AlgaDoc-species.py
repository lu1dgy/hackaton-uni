"""Build AlgaDoc station-level species estimates from published monitoring archives.

Run AlgaDoc-species.py /path/to/data after preparing the source files described in
AlgaDoc-species.md. No access to web services or private site data during a build.
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import date, timedelta
from pathlib import Path
from statistics import mean, median
from zipfile import ZipFile

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / 'design/globe/assets'
OUTLOOK = json.loads((ASSETS / 'AlgaDoc-outlook.json').read_bytes())
TAXA = json.loads((ASSETS / 'AlgaDoc-taxa.json').read_bytes())
CODES = {v['name']: k for k, v in TAXA.items()}
ISSUE = date.fromisoformat(OUTLOOK['issued'])
LIMIT = ISSUE - timedelta(days=2)
EPOCH = date(2000, 1, 1)
MIN_SAMPLES, MIN_YEARS, MIN_POSITIVE = 10, 5, 2
RADIUS = 45

# Explicit identifiers link a monitoring program to the lake, never to a nearby lake.
# Coordinates alone are not used to assign a species to a water body.
STUDIES = {
    254: ('Madison lakes', 'United States', 'Magnuson et al. · NTL LTER', '10.6073/pasta/bd03330e83fc52a5442bb39e131c95e9'),
    426: ('Lake Zurich', 'Switzerland', 'Pomati et al.', '10.1111/fwb.12416'),
    577: ('Lake Inba', 'Japan', 'Iwayama et al.', '10.1007/s11284-017-1482-z'),
    625: ('Müggelsee', 'Germany', 'Langenhaun & Pilotto · LTER', '10.18728/536.0'),
    669: ('Lake Bidighinzu', 'Italy', 'Mariani et al. · Pulina et al.', '10.5268/IW-5.4.868'),
    741: ('Lake Taihu', 'China', 'Qi & Hu · Jiangsu Taihu Station', '10.12199/nesdc.ecodb.mon.2020.dp2011.thl.003'),
    33: ('Western English Channel', 'United Kingdom', 'Widdicombe et al. · L4', '10.1594/PANGAEA.754335'),
    803: ('A Coruña', 'Spain', 'A. Bode · RADIALES', '10.1594/PANGAEA.908800'),
    882: ('Hornsby Shire', 'Australia', 'Davies et al. · Hornsby Shire Council', '10.1038/sdata.2016.43'),
    883: ('Victoria coast', 'Australia', 'Davies et al. · EPA Victoria', '10.1038/sdata.2016.43'),
    884: ('IMOS coast', 'Australia', 'Davies et al. · IMOS National Reference Stations', '10.1038/sdata.2016.43'),
    886: ('Port Hacking', 'Australia', 'Davies et al. · Port Hacking', '10.1038/sdata.2016.43'),
}
HYDRO = {426: 14005, 625: 165102, 741: 148}
FEMC = 'https://www.uvm.edu/femc/data/archive/project/geisha-stormblitzfr/dataset/'
BIO = 'https://doi.org/10.5281/zenodo.15222193'


def read_biotime(raw):
    for study, (water, country, author, doi) in STUDIES.items():
        df = pd.read_csv(raw / f'{study}.csv.gz', dtype={'sample': str})
        assert df.id.eq(study).all()
        if study == 803:
            df = df[df.depth == 0]  # Only surface samples from this protocol.
        for (lat, lon), d in df.groupby(['lat', 'lon']):
            if d.year.nunique() < MIN_YEARS:
                continue
            area = water
            if study == 254:
                prefix = d['sample'].iloc[0].split('_')[0]
                if prefix not in ('ME', 'MO'):
                    continue
                area = 'Lake Mendota' if prefix == 'ME' else 'Lake Monona'
            monthly = study in (741, 625, 669)
            d = d.copy()
            d['date'] = pd.to_datetime(dict(year=d.year, month=d.month, day=15 if monthly else d.day), errors='coerce')
            d = d.dropna(subset=['date'])
            # The BioTIME denominator is an archived sample, not the entire algal biomass.
            # Keep samples with no focal species and never interpret them as proof of absence.
            d = d[(d.n > 0) | (d.b > 0)]
            metric = {426:'biovolume',577:'density'}.get(study)
            rows = []
            for dt, group in d.groupby('date', sort=True):
                if group['sample'].nunique() != 1:
                    continue
                matches = {CODES[x] for x in group.name if x in CODES}
                # Totals represent only the taxa retained by this station archive.
                signal = None
                if metric:
                    amounts = group['b' if metric == 'biovolume' else 'n']
                    if amounts.ge(0).all():
                        signal = float(amounts.sum())
                rows.append((dt.date(), matches, signal))
            loc = f'{lat:.4f}, {lon:.4f}'
            label = loc
            if study == 741:
                label = d['sample'].iloc[0].split('_')[0]
            if study == 577:
                label = d['sample'].iloc[0].split('_', 3)[-1]
            if study == 884:
                area={-42:'Maria Island',-35:'Kangaroo Island',-34:'Port Hacking',-32:'Rottnest Island',-27:'North Stradbroke Island',-19:'Yongala'}.get(int(lat),area)
                label='IMOS · '+loc
            if study == 33:
                label = 'Station L4'
            if study == 803:
                label = 'Surface · 0 m'
            uid = 'bio-' + str(study) + '-' + loc.replace(', ', '-').replace('.', '').replace('--', '-s')
            if study in (883,884):
                uid='au-'+str(study)+'-'+str(int(round(abs(lat)*10000)))+'-'+str(int(round(abs(lon)*10000)))
            key = {426:'zurich',625:'muggelsee',669:'bidighinzu',33:'channel-l4',803:'coruna',882:'hornsby',886:'port-hacking'}.get(study,uid)
            if study == 577:
                key = 'inba-'+label.split('-')[0].lower()
            if study == 254:
                key = 'mendota' if prefix == 'ME' else 'monona'
            if study == 741:
                key = 'taihu-' + label.lower()
            info = dict(id=key, name=area, country=country, location=label, coords=[lat,lon],
                        medium='lake' if study in (254,426,577,625,669,741) else 'sea',
                        source=author, url='https://doi.org/'+doi, dataset='BioTIME 2.0 · study '+str(study)+' · '+{33:'ODbL',426:'ODC-BY',625:'ODC-BY',669:'CC BY-NC-SA',741:'Qi & Hu'}.get(study,'CC BY'),
                        archive=BIO, precision='month' if monthly else 'week')
            if metric:
                info['measure'] = metric
            if study in HYDRO:
                info['lakeId'] = HYDRO[study]
            if key == 'mendota':
                info['lakeId'] = 9086
            yield info, rows


def read_geisha(raw):
    for k, title, country, station, depth, lake, unit in [
        ('erken', 'Lake Erken', 'Sweden', 'Buoy', 20, 12809, 'biomass_ug_l'),
        ('taupo', 'Lake Taupō', 'New Zealand', 'Site A', 10, 1698, 'biovol_um3_ml'),
        ('feeagh', 'Lough Feeagh', 'Ireland', 'AWQMS', .5, None, 'cell_colony_density_ind_l'),
    ]:
        d = pd.read_csv(raw / (k+'.csv'))
        d = d[(d.stationid == station) & (d.min_depth_m == 0) & (d.max_depth_m == depth)].copy()
        d['date'] = pd.to_datetime(d.date_dd_mm_yyyy, format='%d-%m-%Y')
        rows = []
        for dt, frame in d.groupby('date', sort=True):
            if frame.phyto_name.duplicated().any() or not frame[unit].ge(0).all():
                continue
            hits = {CODES[x] for x in frame[frame[unit]>0].phyto_name if x in CODES}
            rows.append((dt.date(), hits, float(frame[unit].sum())))
        info = dict(id=k, name=title, country=country, location=f'{station} · 0–{depth:g} m',
                    medium='lake',source='Stockwell et al. (2021) · GEISHA · FEMC',url=FEMC+k+'-phytoplankton-data',
                    dataset='CC BY 4.0 · derived from local samples', archive='https://creativecommons.org/licenses/by/4.0/', precision='week')
        info['measure'] = {'taupo':'biovolume','erken':'biomass','feeagh':'density'}[k]
        if lake:
            info['lakeId'] = lake
        yield info, rows


def read_california(raw):
    targets = ['Akashiwo_sanguinea','Lingulodinium_polyedra']
    for path in sorted(raw.glob('HABs-*.csv')):
        d = pd.read_csv(path, skiprows=[1])
        if not set(targets+['Avg_Chloro']).issubset(d.columns):
            continue
        d = d[d[targets].ge(0).all(axis=1)].copy()
        d['date'] = pd.to_datetime(d.time, utc=True).dt.date
        d = d.drop_duplicates('date', keep=False).sort_values('date')
        if len(d) < 60:
            continue
        name = re.sub(r'(?<!^)(?=[A-Z])', ' ', path.stem[5:])
        key = 'ca-' + path.stem[5:].lower()
        rows=[]
        for _, row in d.iterrows():
            hits = {CODES[k.replace('_',' ')] for k in targets if row[k]>0}
            chl = float(row.Avg_Chloro) if row.Avg_Chloro>=0 and np.isfinite(row.Avg_Chloro) else None
            rows.append((row.date,hits,chl))
        yield dict(id=key,name=name,country='United States',location='California · '+str(d.Location_Code.iloc[0]),
                   coords=[float(d.latitude.median()),float(d.longitude.median())],medium='sea',
                   measure='chlorophyll',source='CalHABMAP · SCCOOS',url='https://erddap.sccoos.org/erddap/tabledap/'+path.stem+'.html',
                   dataset='Two species with explicit cell counts',precision='week'), rows


def satellite(info):
    lake = info.get('lakeId')
    if not lake or info['precision']=='month':
        return None
    row=OUTLOOK['catalogue'][str(lake)]
    if row[16:18]!=['Lakes_cci','Lakes_cci'] or not row[6]:
        return None
    with ZipFile(ROOT/'modules/outlook/data/AlgaDoc-water.zip') as archive:
        if str(lake) not in archive.namelist():
            return None
        data=np.frombuffer(archive.read(str(lake)),'<i4').reshape(10,-1).T/10.
    return {EPOCH+timedelta(days=int(x)):v for x,v in data[:,:2] if v>=0}, row[6]


def rank(samples):
    years={}
    for season, dt, hits in samples:
        years.setdefault(season,[]).append(hits)
    if len(samples)<MIN_SAMPLES or len(years)<MIN_YEARS:
        return None
    estimates=[]
    for code in sorted(set().union(*(s[2] for s in samples))):
        rates=[mean(code in hits for hits in rows) for rows in years.values()]
        if sum(r>0 for r in rates)<MIN_POSITIVE:
            continue
        p=mean(rates)
        omitted=[(sum(rates)-r)/(len(rates)-1) for r in rates]
        estimates.append(dict(code=code,chance=round(p,6),hits=sum(code in s[2] for s in samples),
                              low=round(min(omitted),6),high=round(max(omitted),6)))
    if not estimates:
        return None
    estimates.sort(key=lambda a:(-a['chance'],a['code']))
    return dict(n=len(samples),seasons=len(years),first=samples[0][1].year,last=samples[-1][1].year,estimates=estimates)


def estimate(info,rows):
    rows=[r for r in rows if r[0]<=LIMIT]
    if not rows:
        return None
    monthly=info['precision']=='month'
    chl=[r[2] for r in rows if r[2] is not None]
    pair=None if chl else satellite(info)
    threshold=float(np.percentile(chl,80)) if len(chl)>=60 else pair[1] if pair else None
    windows=[]
    for lead in (14,30):
        start=ISSUE+timedelta(days=lead)
        mid=start+timedelta(days=3)
        seasonal, elevated, observed, seen=[], [], [], set()
        for dt,hits,value in rows:
            # The day of a monthly sample is unknown. Bin by month, never by a made-up day.
            left=dt if monthly else dt-timedelta(days=(dt-start).days%7)
            if left in seen or left+timedelta(days=6)>LIMIT:
                continue
            center=left if monthly else left+timedelta(days=3)
            distance,year=min((abs((y*12+mid.month)-(center.year*12+center.month)) if monthly else
                              abs((date(y,mid.month,1)+timedelta(days=mid.day-1)-center).days),y)
                              for y in (center.year-1,center.year,center.year+1))
            if distance>(1 if monthly else RADIUS):
                continue
            seen.add(left)
            sample=(year,dt,hits)
            seasonal.append(sample)
            if pair and not chl:
                days=[pair[0].get(left+timedelta(days=j)) for j in range(7)]
                obs=[x for x in days if x is not None]
                value=median(obs) if obs else None
            if threshold is not None and value is not None:
                observed.append((year,value>threshold))
                if value>threshold:
                    elevated.append(sample)
        signal=None
        years=sorted({y for y,_ in observed})
        if len(observed)>=MIN_SAMPLES and len(years)>=MIN_YEARS and chl:
            fractions=[mean(int(x) for y,x in observed if y==yr) for yr in years]
            signal=dict(n=len(observed), hits=sum(x for _,x in observed), seasons=len(years), chance=round(mean(fractions),6))
        windows.append(dict(lead=lead,season=rank(seasonal),high=rank(elevated),signal=signal))
    if not any(w['season'] for w in windows):
        return None
    if any(w['high'] or w['signal'] for w in windows):
        info.update(threshold=round(threshold,6),indicator='sample' if chl else 'lake')
    return dict(**info,first=rows[0][0].year,last=rows[-1][0].year,samples=len(rows),windows=windows)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('raw',type=Path)
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    sites=[]
    for source in (read_geisha,read_biotime,read_california):
        for info,rows in source(args.raw):
            site=estimate(info,rows)
            if site:
                sites.append(site)
    sites.sort(key=lambda s:(s['medium'],s['country'],s['name'],s['location']))
    assert len({s['id'] for s in sites})==len(sites)
    asset=ASSETS/'AlgaDoc-species.json'
    content=json.dumps(dict(issued=ISSUE.isoformat(),radius=RADIUS,stations=sites),ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n'
    if args.check:
        assert asset.read_text()==content
    else:
        asset.write_text(content)
    for s in sites:
        print(s['id'],s['name'],s['samples'],*[str((w['season'] or {}).get('n'))+'/'+str((w['high'] or {}).get('n')) for w in s['windows']])
    print('AlgaDoc',len(sites),'stations',len(content),'characters')


if __name__=='__main__':
    main()
