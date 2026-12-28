"""Reproducible multi-region paired-pixel checks. Keeps seasonal checks distinct from current scenes."""
import datetime as dt,time,json,logging
from .spatial import CACHE,DATA,lake,grid,capture,reduce_frames,utc
from .thermal import write
# Geographic coverage includes inland water across hemispheres and different climate regimes.
LAKES=(1591,1361,982,1698,759,1251,870,1692,154,1304,1381,992,70,695,163,1517,10626,9809,143)
def extract(i):
    base=CACHE/f'p{i}'
    if not base.exists():write(base,lake(i=i))
    g=grid(json.loads(base.read_text()))
    def read(period,n,label):
        p=CACHE/f'ndci/{i}_{label}'
        import numpy as np
        if p.exists():return [(d,np.array(a),np.array(b),c,s)for d,a,b,c,s in json.loads(p.read_text())]
        rows,lost=capture(g,period=period,need=n)
        if rows:
            p.parent.mkdir(exist_ok=True)
            p.write_text(json.dumps([(d,a.tolist(),b.tolist(),c,s)for d,a,b,c,s in rows],separators=(',',':')))
        print(i,label,len(rows),lost)
        return rows
    def interval(center,past=30,after=30):
        return (center-dt.timedelta(days=past)).isoformat()+'T00:00:00Z/'+(center+dt.timedelta(days=after)).isoformat()+'T23:59:59Z'
    now=utc()
    frames=read(interval(now,55,0),5,now.isoformat())
    if not reduce_frames(g,frames,[]).get('recent'):
        # Secondary, explicitly dated open-water evaluation where recent winter/cloud conditions prevent pairing.
        d=dt.date(now.year,8 if float(g['ys'].mean())>0 else 3,1)
        test=read(interval(d),6,str(d))
        if reduce_frames(g,test,[]).get('recent'):frames=test
    if not frames:return
    d=dt.date.fromisoformat(frames[0][0])
    old=[]
    for j in (1,2,3):
        center=d-dt.timedelta(days=round(j*365.2425))
        old.extend(read(interval(center),2,str(center)))
    output=reduce_frames(g,frames,[],old)
    output.update(retrieved=now.isoformat(),purpose='regional check')
    write(DATA/f'AlgaDoc-spatial-{i}.json',output)
    print('result',i,frames[0][0],output.get('change_per_day'),output.get('recent',{}).get('fraction'),output.get('season',{}).get('delta_median'))
def run():
    logging.disable(logging.ERROR)
    for i in LAKES:
        if (CACHE/'pause-atlas').exists():break
        try:extract(i)
        except Exception as e: print('error',i,type(e).__name__);time.sleep(2)
if __name__=='__main__':run()
