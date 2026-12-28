"""Field data with a geographical scope. Avoid attribution by municipality or plant alone."""
from .insitu import CACHE,DATA,save,Shore
from collections import defaultdict,Counter
import json,zipfile,datetime as dt,io,csv,warnings,math
import numpy as np

def brazil(shore):
    # No personal addresses or consumer identifiers are included. Matrix is not assumed to be raw lake water.
    stages=['PONTO DE CAPTAÇÃO','ESTAÇÃO DE TRATAMENTO','SISTEMA DE DISTRIBUIÇÃO','SOLUÇÃO ALTERNATIVA','INTRA-DOMICILIAR']
    labels=['intake_unspecified','treatment','distribution','alternative','indoor']
    out=[]
    with zipfile.ZipFile(CACHE/'sisagua.zip')as z:
        rows=csv.reader(io.TextIOWrapper(z.open(z.namelist()[0]),encoding='latin1'),delimiter=';')
        head=next(rows)
        assert head[27]=='Grupo' and head[13]=='Data da Coleta'
        for r in rows:
            if r[27]!='Cianotoxinas':continue
            date=dt.datetime.strptime(r[13][:10],'%Y/%m/%d').date()
            stage=next((k for k,v in enumerate(stages) if r[17].startswith(v)),None)
            if stage is None:continue
            i=None
            if stage==0 and r[25] and r[26]:
                try:i=shore.lake(float(r[26].replace(',','.')),float(r[25].replace(',','.')))
                except ValueError:pass
            out.append([str(date),r[1],labels[stage],r[28].strip(),r[29].strip(),i])
    out.sort()
    save('SISAGUA',out)
    return dict(start=out[0][0],end=out[-1][0],states=len(set(r[1] for r in out)),records=len(out),after2022=sum(r[0]>='2023'for r in out),
              stages=Counter(r[2] for r in out),analytes=Counter(r[3] for r in out),inside=sum(r[-1] is not None for r in out))

def geneva():
    from scipy.io import loadmat
    # This published Matlab v5 archive holds exactly one datetime array per file.
    # Verify epoch, count, cadence, sequence, and the full time interval.
    def read(name,keys,cadence,start,end):
        d=loadmat(CACHE/name,simplify_cells=True,variable_names=[*keys,'None','__function_workspace__'])
        buf=np.frombuffer(d['__function_workspace__'].tobytes(),'<f8')
        valid=np.flatnonzero((buf>=1.6e12)&(buf<1.65e12))
        t=buf[valid]
        assert np.all(np.diff(valid)==1) and len(t)==d[keys[0]].shape[-1] and np.min(np.diff(t))==cadence
        days=t.astype('i8').astype('datetime64[ms]').astype('datetime64[D]').astype(str)
        assert days[0]==start and days[-1]==end
        return days,d
    h,td=read('genheat.mat',['T','depth'],600000,'2021-03-01','2021-11-30')
    v,adcp=read('geneva.mat',['u_east','u_north','u_up'],900000,'2021-04-01','2021-10-12')
    u,n=adcp['u_east'],adcp['u_north']
    assert n.shape==u.shape==(15,len(v))
    depth=td['depth']
    temp=td['T']
    assert temp.shape==(len(depth),len(h))
    delta=temp[depth==1][0]-temp[depth==21][0]
    def med(x):return round(float(np.nanmedian(x)),5) if np.isfinite(x).any() else None
    # Retain source speed scale, no routing or cross-lake transfer. Different mooring sites.
    heat=[[k,int(sum(h==k)),med(delta[h==k]),*[med(x[h==k]) for x in temp]]for k in sorted(set(h))]
    flow=[[k,int(sum(v==k)),*[med(row[v==k]) for row in np.vstack([u,n])]] for k in sorted(set(v))]
    save('Geneva',dict(thermistor_depth=depth.tolist(),thermal=heat,velocity=flow,
        thermal_columns='date,n,median(T1-T21) and 48 separate depth medians (degrees C)',
        velocity_columns='date,n,15 east and 15 north bin medians in published numerical units, no time-zone shift'))
    return dict(thermistor_profiles=len(h),levels=len(depth),adcp_profiles=len(v),bins=len(n),thermal_days=len(heat),velocity_days=len(flow),
              thermal_range=[heat[0][0],heat[-1][0]],velocity_range=[flow[0][0],flow[-1][0]],matched_temperature_contrasts=int(np.isfinite(delta).sum()))

def filter_water():
    from openpyxl import load_workbook
    def rows(k):
        with zipfile.ZipFile(CACHE/(k+'.zip'))as z:
            book=load_workbook(io.BytesIO(z.read(z.namelist()[0])),read_only=True,data_only=True)
            try:return list(book.worksheets[0].values)
            finally:book.close()
    f=rows('bjcs3rsfph')
    assert 'Sand Filter' in f[0][9]
    data=[]
    for row in f[1:]:
        if not row[0]:continue
        d=dt.date.fromisoformat(str(row[0])[:10])
        # Retain hydraulic/physical outcomes only. The research file is already processed.
        data.append([str(d),*[x if isinstance(x,(float,int)) and math.isfinite(x) else None for x in (row[1],row[2],row[3],row[8],row[9])]])
    ku=[]
    for code in ['j6tnxksy22','y69f3ytz8m']:
        a=rows(code)
        assert [a[6][k] for k in [7,12,17]]==['TU']*3
        for row in a[7:]:
            if isinstance(row[1],dt.datetime):d=row[1].date()
            if not isinstance(row[2],str) or not isinstance(row[17],(float,int)):continue
            ku.append([str(d),row[2],row[3],row[17],row[12],row[7]])
    save('treatment',dict(unnamed_plant=data,kirkuk=ku,plant_columns=['date','temperature','inflow','inlet_turbidity','settled_turbidity','filter_effluent_turbidity'],
            kirkuk_columns=['date','reported_time','temperature','inlet_TU','settled_TU','outlet_TU']))
    def info(rows):
        return dict(start=rows[0][0],end=rows[-1][0],records=len(rows),distinct_days=len(set(r[0]for r in rows)),effluent_numeric=sum(isinstance(r[-1],(float,int))for r in rows))
    return dict(sand_filter=info(data),kirkuk=info(ku))

def run():
    a=dict(SISAGUA=brazil(Shore()),Geneva=geneva(),treatment=filter_water())
    (DATA/'AlgaDoc-regions.json').write_text(json.dumps(a,indent=1,ensure_ascii=False))
    for k,v in a.items():print(k,str(v)[:260])
if __name__=='__main__':run()
