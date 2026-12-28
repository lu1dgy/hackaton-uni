"""Isolated input for the HTTP/Chrome water check. Only the test child imports this file."""
from datetime import UTC, datetime, timedelta
from pathlib import Path
import json
import os
import sys

import requests


def stamp(t):
    return t.isoformat().replace("+00:00", "Z")


def weather(req):
    now = datetime.now(UTC)
    start = now.replace(minute=0, second=0, microsecond=0)
    return dict(mode="live", available_at=stamp(now), source="Test only",
                limitation="Isolated test",
                forecast=[dict(for_time=stamp(start+timedelta(hours=i)), air_temp_c=20,
                               wind_m_s=2, precip_mm=0, shortwave_w_m2=45)
                          for i in range(1, 25)])


def catalogue(url, params=None, **kwargs):
    assert url.endswith("/v1/search")
    directory = Path(os.environ["ALGADOC_SOURCE_TEST"])
    longitude = float(params["bbox"].split(",")[0]) + .001
    mode = (directory/"case").read_text().strip() if 35 < longitude < 36 else "empty"
    if mode == "down":
        raise requests.ConnectionError("Controlled outage")

    def asset(name):
        return {"href": str(directory / (name+".tif")), "raster:bands": [{"scale": .0001}]}

    features = []
    modes = {"empty": [], "rejected": ["land"], "read": ["bad"],
             "partial": ["bad", "clear"], "good": ["clear", "clear"]}
    for i, mask in enumerate(modes[mode]):
        dt = stamp(datetime.now(UTC) - timedelta(days=i+1))
        features.append(dict(id=mode+str(i), properties=dict(datetime=dt),
                             assets=dict(scl=asset(mask), red=asset("red"), rededge1=asset("edge"))))
    response = requests.Response()
    response.status_code = 200
    response._content = json.dumps(dict(features=features)).encode()
    return response


if __name__ == "__main__":
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin
    for band, value, res in [("clear", 6, .001), ("land", 4, .001),
                             ("red", 2000, .0005), ("edge", 1900, .001)]:
        with rasterio.open(band+".tif", "w", driver="GTiff", height=160, width=160,
                           count=1, dtype="uint16", crs="EPSG:4326",
                           transform=from_origin(35.55, 32.86, res, res)) as f:
            f.write(np.full((160, 160), value, dtype=np.uint16), 1)
elif os.environ.get("ALGADOC_SOURCE_TEST") and sys.argv[-1:] == ["water"]:
    requests.get = catalogue
