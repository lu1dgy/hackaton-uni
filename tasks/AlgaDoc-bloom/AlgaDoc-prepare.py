"""Build the local AlgaDoc station series from downloaded raw files. Use Python, NumPy, pandas."""
import argparse
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "design/globe/assets"
TAXA = json.loads((ASSETS / "AlgaDoc-taxa.json").read_bytes())
NAMES = {t["name"]: k for k,t in TAXA.items()}
SERIES = {"32316":"signal","00010":"water","72443":"fdom","72255":"velocity",
          "63680":"turbidity","00300":"oxygen","99133":"nox"}
STATIONS = {
    "nokomis": ("Nokomis Beach",27.12332,-82.47122),
    "boca": ("Boca Grande Pier",26.80562,-82.27415),
    "venice": ("Venice Beach",27.10034,-82.46089),
    "pass": ("New Pass Dock",27.33375,-82.57938),
    "pier": ("Mullet Key, Gulf Pier",27.61330,-82.7391),
}


def pack(frame, **info):
    frame = frame.dropna(subset=["signal"]).sort_index()
    assert frame.index.is_unique and np.isfinite(frame.signal).all() and frame.signal.min() >= 0
    frame.insert(0, "date", frame.index.strftime("%Y-%m-%d"))
    print(info["name"], len(frame), frame.date.iloc[0],frame.date.iloc[-1], frame.count().to_dict())
    return {**info,"columns":list(frame.columns),"rows":json.loads(frame.round(5).to_json(orient="values"))}


def lake():
    with zipfile.ZipFile(ROOT / "tasks/AlgaDoc-history/AlgaDoc-Kinneret.zip") as z:
        def read(kind):
            df = pd.read_csv(z.open("AlgaDoc-Kinneret/AlgaDoc-GEISHA-"+kind+".csv"))
            df["date"] = pd.to_datetime(df.date_dd_mm_yyyy,format="%d-%m-%Y")
            return df
        bio,chem,temp,met=map(read,["biomass","chemistry","temperature","weather"])
    assert set(bio.stationid)=={"A"} and set(bio.integrated_y_n)=={"y"}
    x=bio.pivot(index="date",columns="phyto_name",values="biomass_ug_l")
    assert not x.isna().any().any() and x.min().min()>=0
    codes=sorted(set(x.columns)&set(NAMES))
    frame=pd.DataFrame({"signal":x.sum(axis=1)})
    # The denominator includes the unmatched part of the assemblage.
    for name in codes:
        frame[NAMES[name]]=x[name]
    frame["other"]=(frame.signal-x[codes].sum(axis=1)).clip(lower=0)
    pars={"doc_mg_l":"doc","tn_ug_l":"tn","tp_ug_l":"tp","chla_ug_l":"chl","secchi_m":"secchi"}
    c=chem[chem.variable.isin(pars)].pivot(index="date",columns="variable",values="value").rename(columns=pars)
    t=temp[temp.depth_m==0].groupby("date").water_temperature_c.mean().rename("water")
    w=met.set_index("date")[["avg_wind_m_s","air_temp_c","rain_mm","radiation_j_sec_m2"]]
    w.columns=["wind","air","rain","radiation"]
    # Only same-day values in a row. Never fill gaps using observations from the future.
    frame=frame.join(c).join(t).join(w)
    return pack(frame,id="kinneret",name="Lake Kinneret",area="Station A, Israel",medium="lake",
                coords=[32.82175,35.59240],description="Integrated phytoplankton biomass to the thermocline",
                unit="µg/L",test="2007-01-01",source="GEISHA / FEMC",lakeId=1414,
                url="https://www.uvm.edu/femc/data/archive/project/geisha-stormblitzfr/dataset/kinneret-phytoplankton-data",
                notes="102 reported categories. Sampling depth varies. Cell volume methods changed in 2006. Chemistry and surface temperature cover different depths.")


def marine(cache):
    raw=pd.DataFrame([r for f in sorted(cache.glob("fwc*.json")) for r in json.loads(f.read_bytes())])
    assert raw.HAB_ID.is_unique and set(raw.NAME)=={"Karenia brevis"} and NAMES["Karenia brevis"]=="M01"
    raw["date"]=pd.to_datetime(raw.SAMPLE_DATE,unit="ms")
    for key,(name,lat,lon) in STATIONS.items():
        s=raw[(raw.LATITUDE==lat)&(raw.LONGITUDE==lon)&(raw.DEPTH==.5)&(raw.COUNT_>=0)]
        a=s.groupby("date").COUNT_.max().rename("signal").to_frame()
        prefix="" if key=="nokomis" else key
        sea,met=[json.loads((cache/(prefix+k+".json")).read_bytes()) for k in ("sea","met")]
        assert sea["hourly_units"]["ocean_current_velocity"]=="km/h"
        assert met["daily_units"]["wind_speed_10m_mean"]=="km/h"
        assert sea['utc_offset_seconds']==met['utc_offset_seconds']==0
        v=pd.DataFrame(sea["hourly"])
        v.index=pd.to_datetime(v.pop("time")).dt.normalize()
        v["speed"]=v.ocean_current_velocity/3.6
        v["sin"]=np.sin(np.deg2rad(v.ocean_current_direction))*v.speed
        v["cos"]=np.cos(np.deg2rad(v.ocean_current_direction))*v.speed
        f=v[["sea_surface_temperature","speed","sin","cos"]].groupby(level=0)
        h=f.mean().where(f.count()>=18).rename(columns={"sea_surface_temperature":"water"})
        m=pd.DataFrame(met["daily"])
        m.index=pd.to_datetime(m.pop("time"))
        m.columns=["air","rain","solar","wind"]
        m.wind/=3.6
        grid=lambda x: [round(x[k],4) for k in ["latitude","longitude"]]
        yield pack(a.join(h).join(m),id=key,name=name,area="Florida, USA",medium="sea",
                   coords=[lat,lon],description="Karenia brevis at 0.5 m, daily maximum",unit="cells/L",
                   test="2023-01-01",threshold=100000,species="M01",source="FWC–FWRI HAB Monitoring Database",
                   url="https://myfwc.com/research/redtide/monitoring/database/",
                   notes=f"FWC and partners sample routinely and in response to blooms. Marine grid {grid(sea)} and ERA5 grid {grid(met)} via Open-Meteo. Surface conditions can differ at intake depth.")


def hamp(cache):
    # Fixed five-taxon panel. A missing count (even a presence flag) is never an absence.
    names=["Alexandrium ostenfeldii","Dinophysis acuminata","Dinophysis acuta",
           "Pseudo-nitzschia seriata","Pseudo-nitzschia pungens"]
    codes=[NAMES[n] for n in names]
    with zipfile.ZipFile(cache/"PMAN.zip") as archive:
        for feature in json.loads((cache/"cangeo.json").read_bytes())["features"]:
            attr=feature["attributes"]
            def read(key,cols):
                file="PMAN/"+attr[key].split(chr(92))[-1]
                frame=pd.read_csv(archive.open(file),encoding="latin1")
                frame.columns=cols
                frame=frame[frame.depth==0].copy()
                frame.date=pd.to_datetime(frame.date,format="mixed")
                return frame
            x=read("Phytoplank",["date","depth","name","author","value","presence","note"])
            x=x[x.name.isin(names)]
            x=x[~x.duplicated(["date","name"],keep=False)]
            x=x[(x.value>=0)&((x.value>0)==(x.presence==1))]
            y=x.pivot(index="date",columns="name",values="value").reindex(columns=names).dropna()
            if len(y)<250:continue
            y.columns=codes
            y.insert(0,"signal",y.sum(axis=1))
            bottle=read("Bottle_Bou",["date","depth","water","salinity","secchi","chl","nitrate","phosphate","silicate"])
            bottle=bottle[~bottle.duplicated("date",keep=False)].set_index("date").drop(columns="depth")
            y=y.join(bottle)
            y.index=y.index.normalize()
            y=y[~y.index.duplicated(keep=False)]
            yield pack(y,id="hamp"+str(attr["FID"]),name=attr["Station"][5:],area="Québec, Canada",
                       medium="sea",panel=True,coords=[attr["Latitude"],attr["Longitude"]],
                       description="Combined count of five marine taxa at 0 m",unit="cells/L",test="2006-01-01",
                       source="Fisheries and Oceans Canada, HAMP",
                       url="https://open.canada.ca/data/en/dataset/ccbffcfc-d81d-438a-ab1c-08df0e7525d8",
                       notes="Surface counts for five fully enumerated taxa only. Other species are outside this denominator. Only same-time bottle measurements enter the model. Contains information under the Open Government Licence – Canada.")


def river(cache):
    data={}
    for code,key in SERIES.items():
        files=sorted((cache/"freeport").glob(code+"-*.csv.gz"))[:19]
        assert len(files)==19,(code,len(files))
        rows=pd.concat([pd.read_csv(f,dtype={"parameter_code":str,"statistic_id":str}) for f in files])
        assert set(rows.parameter_code)=={code} and set(rows.monitoring_location_id)=={"USGS-11447650"}
        assert rows.time_series_id.nunique()==1 and set(rows.statistic_id)=={"00011"}
        rows=rows[rows.approval_status.isin(["Approved","Provisional"]) & rows.qualifier.isna()].copy()
        rows.index=pd.to_datetime(rows.time, utc=True)
        assert rows.index.is_unique
        x=rows.value.astype(float)
        if key=="velocity":
            assert set(rows.unit_of_measure)=={"ft/s"}
            x=x*0.3048
        if key=="signal":
            x=x.where(x>=0)
        g=x.resample("D")
        data[key]=g.median().where(g.count()>=72)
    return pack(pd.DataFrame(data),id="freeport",name="Sacramento River",area="Freeport, USA",
                medium="river",coords=[38.455664,-121.501617],description="Daily median chlorophyll fluorescence",
                unit="µg/L equivalent",test="2023-01-01",source="USGS 11447650",
                url="https://waterdata.usgs.gov/monitoring-location/USGS-11447650/all-graphs",
                notes="Daily medians require 72 unqualified readings per channel. Includes provisional data. Organic fluorescence is a proxy, distinct from dissolved organic carbon.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache",type=Path)
    args=parser.parse_args()
    stations=[lake(),*marine(args.cache),river(args.cache),*hamp(args.cache)]
    result={"version":1,"asOf":"2026-12-28","stations":stations,
            "names":{k:v["name"] for k,v in TAXA.items()}}
    (ASSETS/"AlgaDoc-bloom.json").write_text(json.dumps(result,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n")
