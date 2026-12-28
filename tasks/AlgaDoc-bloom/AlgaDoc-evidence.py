"""Build the small, local overlap for the AlgaDoc bloom cards. No network access."""
from pathlib import Path
from datetime import date, timedelta
from zipfile import ZipFile
import json
import struct
import sys
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
DATA=ROOT/'modules/outlook/data'
ASSETS=ROOT/'design/globe/assets'
EPOCH=date(2000,1,1)

def glcd_predictions(frame, lead, archive, gap):
    # Reproduce the GLCD D-727 arm of AlgaDoc-coverage.py on its frozen roster.
    # The calendar stores the D-1458 arm, so GLCD needs a separate calculation.
    issues=frame[0].issue.astype(int)
    days=np.arange((date(2025,1,1)-EPOCH).days)
    phase=(days+1)%365.2425
    middle=(issues+lead+4)%365.2425
    season=np.abs((middle[None,:]-phase[:,None]+182.62125)%365.2425-182.62125)<=28
    cutoff=(date(2017,1,1)-EPOCH).days
    result=np.full(frame.shape,np.nan)
    for j,rows in enumerate(frame):
        if not rows.ok.any():continue
        data=np.frombuffer(archive.read(str(rows.id[0])),'<f4').reshape(3,-1).T
        data=data[data[:,0]>=(date(2002,1,1)-EPOCH).days]
        dt=data[:,0].astype(int)
        high=data[:,1].astype(float)>rows.p80[0]
        m=season[dt]
        ref=m[dt<cutoff]
        prior=ref[high[dt<cutoff]].sum(axis=0)/np.maximum(ref.sum(axis=0),1)
        recent=m & (dt[:,None]>=cutoff) & (dt[:,None]<=issues-gap)
        p=(recent[high].sum(axis=0)+15*prior)/(recent.sum(axis=0)+15)
        result[j]=[round(float(v),5) for v in p]
    return result

def season_checks():
    # Only complete, non-overlapping weeks with two or more observed days.
    # Validate the cohort and score against the independently frozen evaluation.
    history=json.loads((DATA/'AlgaDoc-history-age.json').read_bytes())
    saved=ROOT/'tasks/AlgaDoc-learning/AlgaDoc-evaluation/AlgaDoc-calendar.npz'
    out={}
    with np.load(saved,allow_pickle=False) as data, ZipFile(DATA/'AlgaDoc-GLCD.zip') as glcd:
        for panel,product in [('CCI','Lakes_cci'),('GLCD','GLCD250-MOD')]:
            out[product]={}
            for h in ('14','30'):
                reference=history[product][h]
                gap=reference['history_gap_days']
                # Exclude the extra 28 December issue from the Sunday series.
                frame=data[panel+h][:,:-1].view(np.recarray)
                valid=frame.ok & (frame.n>=reference['minimum_days'])
                values=frame['p_d'+str(gap)] if panel=='CCI' else glcd_predictions(frame,int(h),glcd,gap)
                p=values[valid]
                y=frame.event[valid]
                if (len(p)!=reference['weeks'] or len(np.unique(frame.id[valid]))!=reference['lakes']
                    or not np.isin(y,[0,1]).all() or not np.isclose(np.mean((p-y)**2),reference['brier_gap'],atol=1e-7,rtol=0)):
                    raise ValueError('Recheck the seasonal validation archive '+panel+' '+h+' '+str(np.mean((p-y)**2)))
                bins=[]
                for i in range(10):
                    use=(p>=i/10)&((p<(i+1)/10) if i<9 else (p<=1))
                    if use.any():bins.append([10*i,int(use.sum()),float(p[use].mean()),float(y[use].mean())])
                out[product][h]=dict(period=reference['period'],gap=gap,lakes=reference['lakes'],bins=bins)
    return out

def build():
    stations=json.loads((ASSETS/'AlgaDoc-bloom.json').read_bytes())
    catalogue=json.loads((ASSETS/'AlgaDoc-taxa.json').read_bytes())
    for key,name in stations['names'].items():
        if catalogue[key]['name']!=name:
            raise ValueError('Catalogue mismatch for '+key)
    calibration={product:{'season':leads} for product,leads in season_checks().items()}
    tests=json.loads((DATA/'AlgaDoc-transfer.json').read_bytes())
    weather=json.loads((DATA/'AlgaDoc-anomalies.json').read_bytes())
    for h in ('14','30'):
        for product,model,mode,split,period in [
            ('Lakes_cci',tests[h]['olci'],'olci','test','2022'),
            ('GLCD250-MOD',weather['glcd'+h],'atmosphere','geographic','2023–24')]:
            if not model['enabled']:continue
            check=model[split]
            calibration[product].setdefault(mode,{})[h]=dict(lakes=check['lakes'],period=period,bins=check['reliability'])
    joined={}
    with ZipFile(DATA/'AlgaDoc-water.zip') as z:
        for s in stations['stations']:
            key=str(s.get('lakeId'))
            if s['medium']!='lake' or s.get('confirmed') or s['unit']!='µg/L' or key not in z.namelist():continue
            if key in joined:raise ValueError('Choose one local sampling protocol per lake before release')
            if 'other' not in s['columns'] or not set(s['columns']).intersection(catalogue):continue
            # The screened archive stores 10 transposed columns of little-endian tenths.
            # The first two are UTC day and daily mean chlorophyll-a (mg/m³).
            raw=z.read(key)
            if len(raw)%40:raise ValueError('Invalid water series')
            n=len(raw)//40
            values=struct.unpack_from('<'+str(n*2)+'i',raw)
            start=date.fromisoformat(s['rows'][0][0])-timedelta(days=6)
            stop=min(date.fromisoformat(s['rows'][-1][0])+timedelta(days=6),date.fromisoformat(stations['asOf']))
            daily=[]
            for dt,value in zip(values[:n],values[n:]):
                when=EPOCH+timedelta(days=dt//10)
                if start<=when<=stop:daily.append([when.isoformat(),value/10])
            if daily:joined[key]={'station':s['id'],'daily':daily}
    return {'asOf':stations['asOf'],'product':'Lakes_cci','checks':calibration,'lakes':joined}

if __name__=='__main__':
    path=ASSETS/'AlgaDoc-bloom-evidence.json'
    content=json.dumps(build(),separators=(',',':'),allow_nan=False)+'\n'
    if '--check' in sys.argv:
        if path.read_text()!=content:raise SystemExit('Regenerate the AlgaDoc bloom evidence')
    else:path.write_text(content)
    print('AlgaDoc · station overlap and calibration',len(content),'bytes')
