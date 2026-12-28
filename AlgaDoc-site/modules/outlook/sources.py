"""Reproducible AlgaDoc archive downloads. Public downloads only, no credentials."""
from pathlib import Path
import csv, hashlib, json, os, time, gzip
import requests

DATA = Path(__file__).resolve().parent / 'data'
CACHE = Path(os.environ.get('ALGADOC_RESEARCH',Path.home()/'.cache/algadoc/research'))
DAILY = ('temperature_2m_mean','pressure_msl_mean','wind_speed_10m_mean','precipitation_sum','shortwave_radiation_sum','wind_direction_10m_dominant')
ARCHIVE = 'https://archive-api.open-meteo.com/v1/archive'
ENSEMBLE = 'https://seasonal-api.open-meteo.com/v1/seasonal'
RECORD = 'https://zenodo.org/records/20347115'
FILES = {'hylak_id.zip':'918a40bc47246a0302b3457b6fbc33c5','hylak_id_description.csv':'1fc8ee8fabcaa8bc55bb719bbf779c4a'}

def prepare():
    CACHE.mkdir(exist_ok=True,parents=True)
    for file,checksum in FILES.items():
        path=CACHE/file
        if not path.exists():
            r=requests.get(RECORD+'/files/'+file+'?download=1',timeout=180)
            r.raise_for_status()
            path.write_bytes(r.content)
        if hashlib.md5(path.read_bytes()).hexdigest()!=checksum:
            raise ValueError('Invalid published file checksum '+file)

def sites():
    with (CACHE/'hylak_id_description.csv').open() as f:
        return {int(r[0]):(float(r[1]),float(r[2]),r[3],int(r[4]),r[6]) for r in list(csv.reader(f))[1:]}

def meteo(lat,lon,start=None,end=None):
    params=dict(latitude=lat,longitude=lon,timezone='GMT',wind_speed_unit='ms',daily=','.join(DAILY),cell_selection='nearest')
    if start:
        params.update(models='era5',start_date=str(start),end_date=str(end))
    else:
        params.update(models='ecmwf_ec46',forecast_days=37)
    r=requests.get(ARCHIVE if start else ENSEMBLE,params=params,timeout=(7,40))
    r.raise_for_status()
    d=r.json()
    if not d.get('daily',{}).get('time'): raise ValueError('Missing weather')
    return d

def sample_ids():
    # Stratification by geographic cell. Start with reference locations used in field checks.
    meta=sites()
    ids=[1414,9,16,11,78,792,1261,1282,1,1249]
    cells=set()
    for i in sorted(meta,key=lambda i:-meta[i][3]):
        lat,lon,_,n,_=meta[i]
        cell=(int((lat+90)//7),int((lon+180)//7))
        if cell in cells or i in ids or n<800: continue
        cells.add(cell)
        ids.append(i)
        if len(ids)==120: break
    return ids

def weather_history():
    meta=sites()
    dest=CACHE/'era5'
    dest.mkdir(exist_ok=True)
    for j,i in enumerate(sample_ids()):
        path=dest/f'{i}.json.gz'
        if path.exists(): continue
        try:
            output=meteo(*meta[i][:2],'2016-01-01','2022-12-31')
            path.write_bytes(gzip.compress(json.dumps(output,separators=(',',':')).encode(),mtime=0))
            print(j+1,i,len(output['daily']['time']))
        except requests.RequestException as exc:
            print(i,str(exc)[:100])
            if getattr(exc.response,'status_code',0)==429:
                reason=exc.response.text.lower()
                if 'daily' in reason:break
                time.sleep(3650 if 'hourly' in reason else 90)
        time.sleep(108)
if __name__=='__main__':
    prepare()
    weather_history()
