# AlgaDoc — Weather module 2.0.0

Standalone Python 3.11+ module, standard library only. It implements the current team
contract in [main/tasks/contract.md](https://github.com/lu1dgy/hackaton-uni/blob/main/tasks/contract.md)
and [main/tasks/yasha.md](https://github.com/lu1dgy/hackaton-uni/blob/main/tasks/yasha.md).
Russian integration notes: [HANDOFF_RU.md](HANDOFF_RU.md).
**V3 outage/recovery acceptance and server integration:** [HANDOFF_V3_RU.md](HANDOFF_V3_RU.md);
three controlled risk inputs and observed diagnostics in [examples/weather_v3_ilya](examples/weather_v3_ilya).

**Historical ERA5 (station A, IOLR):** [runbook, tables and checks](modules/weather/history/README_RU.md).
**Historical analysis 2000–2020:** [research report, reproducible commands and results](modules/weather/history_analysis/REPORT_RU.md).

## Quick start

From the repository root:

```sh
python -m unittest discover -s tests -v
python -m modules.weather.cli --request examples/request.json --now
python -m modules.weather.cli --request examples/weather_archive_response.json --mode archive --snapshot examples/weather_archive_response.json
python -m modules.weather.smoke --timeout 15 --output weather_live_results.json
```

Live calls need Internet access (Open-Meteo); no API key. The smoke command refreshes
as_of for all 11 locations and exits nonzero if any expected forecast is incomplete.
The supplied dates are archived examples, not live requests; --now sets current UTC.

## Python API

```python
from modules.weather import WeatherService
from modules.weather.models import isoformat_z, utc_now

service = WeatherService()
request = {"reservoir_id": "kinneret", "lat": 32.82, "lon": 35.59,
           "as_of": isoformat_z(utc_now()), "horizon_hours": 24}

weather = service.fetch(request, mode="live")   # only weather block
result = service.fetch_result(request, mode="live")  # request + weather, finalized as_of
```

For joint weather + water live acquisition, pass the same initial request to both
modules and finalize the common request.as_of after both finish, not before;
available_at remains the first receipt timestamp. For a historical evaluation
use mode="archive" and keep as_of unchanged. The default mode="auto" uses archive
for requests older than 15 minutes, never substitutes a current forecast for history.
Explicit live rejects an old as_of; use a fresh UTC timestamp.

For archive or simulation, optionally pass a complete matching record as snapshot.
Simulation requires mode="simulation" on the fixture and never reads/writes real cache
or contacts weather API. No source observations are generated. Forecast time slots
are the next N full UTC hours; missing numbers remain null, missing timestamps are not
invented. Incomplete coverage is reported in limitation.

## Cache and fallback

The default storage directory is data/weather. Atomic JSON snapshots are isolated
by SHA-256 of reservoir ID, normalized coordinates and horizon, and retain original
availability timestamps. Historical selection only sees records available at as_of.
Freshness is 900 s; cache reused only if all requested hourly slots are still present.
A provider failure returns an archive fallback with original timestamp and visible
age (up to 6 hours by default, only remaining future slots) or an empty forecast with
a reason. Source data is never overwritten on failure. Both TTLs can be configured
through WeatherService; history retention/cleanup is the application's responsibility.

CLI invalid request -> error JSON on stderr and exit 1. A valid request with no
weather data -> normal response envelope, empty forecast and limitation; exit 0
(for integration, not proof of successful provider fetch). Use the smoke command for
strict live completeness acceptance. Legacy --offline ID only works if a unique
site/coordinate/horizon key exists; prefer archive mode with full request.

## Examples and validation

- examples/weather_live_response.json: actual receipt on 2026-12-27.
- examples/weather_live_acceptance.json: actual 11-point smoke, saved as received.
- examples/weather_archive_response.json: an archived six-hour Erie response derived
  from the team's checks.json; no re-fetch.
- examples/weather_failure_response.json: actual transient connection failure.
- examples/weather_acceptance_requests.json: eight team sites, Erie, land check,
  and a new test coordinate.
- TEST_REPORT.md: results, including first attempt failures and successful retries.

Archived examples must not be represented as current forecasts. The module only
retrieves modeled air temperature, wind, precipitation and shortwave radiation.
It does not detect blooms, measure water chemistry/toxins, or calculate risk.
