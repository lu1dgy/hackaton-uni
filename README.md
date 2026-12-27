# Freshwater Early-Warning — Weather Module

Standalone weather-data module for the team's freshwater early-warning prototype.
It accepts the shared `request` object and returns the corresponding `weather`
block. It does **not** calculate bloom risk or analyze water quality.

## Requirements
- Python 3.11+
- Python standard library only
- Internet access for live Open-Meteo requests

## Quick start
```bash
python -m modules.weather.cli --request examples/request.json
python -m modules.weather.cli --offline demo-01
python -m unittest discover -s tests -v
```

Successful responses are saved to `data/weather/<reservoir_id>_latest.json`.
Set `as_of` to the current UTC timestamp before making a live request.
Offline mode reads the last successful snapshot without network access.

## Python API
```python
from modules.weather import WeatherService
service = WeatherService()
weather = service.fetch(request)              # weather block
result = service.fetch_result(request)        # request + weather envelope
saved = service.load_saved("demo-01")         # offline read
```

## Output and limitations
The weather block contains `mode`, `source`, `available_at`, `issued_at`,
`forecast`, `observations`, `units`, `provider_timezone`, and `limitation`.
`issued_at` is null because the standard Open-Meteo forecast response does not
provide a forecast issue timestamp. `observations` is empty: forecast values
are not station observations. Weather is not water-quality or toxin evidence.
Missing hourly values remain null and are identified in `missing_fields`.

## Demo fixtures
The team's `before`, `alert`, and `missing` scenarios are simulation fixtures
for UI/integration testing, not live measurements or model output. Do not feed
them into live risk calculations as verified environmental evidence.

## Errors and offline behavior
Expected errors: `RequestValidationError`, `WeatherProviderError`, and
`WeatherStorageError`. The CLI emits a JSON object with an `error` field to
stderr and exits with code 1. A failed live request does not overwrite the last
successful snapshot.

## Provider extension
A future IMS adapter can implement `get_forecast(lat, lon, as_of, horizon_hours)`
and return `forecast`, `provider_timezone`, and `units`; the public service
contract can remain unchanged.
