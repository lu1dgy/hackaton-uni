"""Off-season extension. Screen a tie-point window first to avoid fetching unusable pixels."""
from pathlib import Path
import runpy,sys,json,os,math,hashlib
import h5py,numpy as np
R=Path(__file__).resolve().parent
O=runpy.run_path(str(R/'AlgaDoc-v3-olci.py'))
S=runpy.run_path(str(R/'AlgaDoc-v3.py'))
V=O['V'];C=O['C'];path=O['path']
def candidates():
    profiles=S['swiss'](list(S['I']['samples'](history=True)),True)[0]
    ids={r['source_record'].split('/')[0]for r in profiles}
    main=list(O['swiss_candidates']())
    eligible=[]
    for score,day,scene,rows in main[15:]:
        if not any(r['profile']in ids for r in rows):continue
        if day[5:7]not in ('02','03','04','09','10','11') or score>64:continue
        eligible.append((score,day,scene,rows))
    order=[];weeks=set()
    for entry in eligible:
        week=O['dt'].date.fromisoformat(entry[1]).isocalendar()[:2]
        if week not in weeks:order.append(entry)
        weeks.add(week)
    return order+[v for v in eligible if v not in order]
def screen(scene,rows):
    item='v3-item-'+scene+'.json'
    if not path(item).exists():
        if '--fetch'not in sys.argv:raise FileNotFoundError(item)
        V['get'](item,'https://planetarycomputer.microsoft.com/api/stac/v1/collections/sentinel-3-olci-wfr-l2-netcdf/items/'+scene,300000)
    d=V['earlier'](item);assert d['id']==scene
    assets=d['assets'];session=O['Ranges'](assets,scene.split('_')[0]+'-'+scene.split('_')[4])
    def op(k):return h5py.File(O['O']['OfflineRangeFile'](assets[k],session),'r')
    with op('tie-geo-coordinates') as f:
        lat,lon=[f[k][:]*float(f[k].attrs['scale_factor'][0]) for k in ('latitude','longitude')]
        sx=int(f.attrs['ac_subsampling_factor'][0])
    xs,ys=[np.asarray([float(rows[0][k])])for k in ('lon','lat')]
    rr,cc,ok=O['O']['localize'](lat,lon,ys,xs,sx)
    y,x=int(rr[0]),int(cc[0])
    result=dict(scene=scene,r=y,c=x,approx_in_swath=bool(ok[0]),eligible_pixels_9x9=0)
    if ok[0] and 4<=x and 4<=y:
        with op('wqsf')as f:
            ds=f['WQSF']
            flags={k:int(v)for k,v in zip(ds.attrs['flag_meanings'].decode().split(),ds.attrs['flag_masks'])}
            bad=sum(v for k,v in flags.items()if k in O['O']['BAD'])
            w=ds[y-4:y+5,x-4:x+5]
            good=((w&bad)==0)&(((w&flags['INLAND_WATER'])!=0)|(((w&flags['WATER'])!=0)&((w&flags['LAND'])==0)))
            result['eligible_pixels_9x9']=int(good.sum())
    t=path('v3-screen-'+scene+'.json')
    if t.exists():assert result==json.loads(t.read_bytes())
    else:
        temp=t.with_suffix('.part');temp.write_text(json.dumps(result));temp.replace(t)
    return result
def main():
    n=0
    for score,day,scene,rows in candidates()[:35]:
        if '--fetch' not in sys.argv and not path('v3-screen-'+scene+'.json').exists():continue
        if '--fetch'in sys.argv and O['disk']()>306_000_000:break
        try:
            result=screen(scene,rows)
            print(day,result['eligible_pixels_9x9'],O['disk'](),flush=True)
            if result['eligible_pixels_9x9']>=5:
                O['runjob'](scene,rows)
        except Exception as e:
            print(scene,type(e).__name__,flush=True);n+=1
            if '--fetch'not in sys.argv:raise
            if n>=3:break
if __name__=='__main__':main()
