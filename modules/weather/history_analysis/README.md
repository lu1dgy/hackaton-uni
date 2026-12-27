# AlgaDoc — historical weather context and research (merged)

Merged acquisition and independent history analysis for Tal A, Kinneret,
2000–2020 (ERA5 and IOLR). The research uses real, archived source data
from the acquisition branch; existing Live, fallback and risk contracts
are unchanged. No predictor has been trained.

- [Russian research report and reproduction commands](REPORT_RU.md)
- [Source data, licenses and acquisition runbook](../history/README_RU.md)
- [Results](results/)

## Run offline (Python 3.11+, standard library only)

From the repo root, once the upstream CSV is available:

```sh
python -m modules.weather.history_analysis /path/to/AlgaDoc-weather.csv --reservoir-id kinneret --site-id kinneret-tal-a --event 2020-02-29
python -m modules.weather.history_analysis /path/to/AlgaDoc-weather.csv --reservoir-id kinneret --site-id kinneret-tal-a --events events.json > historical-context.json
```

`events.json` is a JSON array of ISO dates (IOLR Date normalized to YYYY-MM-DD)
or ISO timestamps with explicit timezone (Robert's observed_at). Example:
`["2020-02-29", "2020-03-06T08:30:00Z"]`. These are example arguments,
not claims about which dates IOLR collected samples. Use `--no-seasonal` for
a quick single-year run. Output is JSON on stdout, and input files are never
modified. For the Tal A station use 32.82058, 35.58735, not the old Kinneret
coordinates. UTC timestamps in CSV must have Z or an explicit UTC offset;
blanks in measurement fields mean missing. Conflicting duplicate hours,
nonfinite values, changed site or cell coordinates and other models are
rejected. Identical repeated hours collapse, retaining earliest documented receipt.

## Semantics

- Date-only events use midnight UTC. For a subhour satellite timestamp, floor
  to the last whole UTC hour and select timestamps in
  `[window_end - hours, window_end)` exactly as the task defines.
  Both original event and exclusive endpoint are returned.
- 24/72/168 hour summaries: air temperature, scalar wind speed and radiation
  means, precipitation sum. The input is already in task units (C, m/s, mm,
  W/m²). No resampling or zero filling. Each scalar aggregate is null unless
  all its expected hourly values exist; counts/statuses expose the gaps.
- Meteorological wind FROM direction: speed-weighted vector mean, not arithmetic
  mean of angles. Calm hours contribute zero vectors even if direction is missing.
  A missing non-calm direction or a zero resultant gives null with distinct status.
  No projection to intake until its coordinates are confirmed.
- Seasonal baseline: for each preceding calendar year, calculate all complete
  windows ending at the same UTC hour in the same month. Take the median by year,
  then median across years (equal year weight). Exclude the event's year and all
  subsequent years. Report separate year counts and complete days for every
  field. A prior month is admitted per field only if every daily window in
  that month is complete. Incomplete months remain visible in coverage.
  The context returns a reference with one or more qualifying years; the
  research feature table requires at least three prior complete years.
  Difference is event minus reference in original units; no direction anomaly.
  A null current value or missing reference means null difference.
- ERA5 reanalysis receipt is not historical forecast issuance. Latest receipt
  of included event rows is surfaced. Even if the underlying timestamps precede
  an event, reanalysis does not simulate knowledge available at that time.

## Compatibility with Ilya / Sasha

The operational contract stays `request, weather, water -> risk, diagnostics`.
`weather.forecast` is strictly future relative to request.as_of and must have
been available at as_of. Do not put historical weather in that array, fake
available_at, backdate a later Sentinel delivery, or convert IOLR biomass to NDCI.
Current ndci-screen-v1 uses NDCI for status and forecast for diagnostics/quality,
not weather history for status. This addition does not claim calibrated risk,
predictive skill, toxins, flow speed or water temperature.

The standalone output can be displayed in a Historical Context panel. To attach
it to an existing assessment JSON, add `--assessment assessment.json` with one
`--event`. This adds only a top-level `historical_weather` block, a proposed
optional UI field, not a change to the agreed risk schema. The reservoir ID
and exact requested coordinates must match; the event cannot be after as_of.
Select the event from the correctly matched water observation in the caller.
The original request/weather/water/risk payload is untouched. Older fixtures at
32.82, 35.59 cannot be enriched with Tal A weather under the same reservoir ID.

## Verification

```sh
python -m unittest discover -s tests -v
ALGADOC_ILYA_ROOT=/path/to/ilya-checkout python -m unittest discover -s tests -v
```

63 tests passed with the separate Ilya checkout enabled; Ilya's own
42 tests passed separately at bf30dbd281749652bf3aa7c5ecaeafc23c66ff28.
All 3,288 real event windows (29,592 comparisons) agree with the published
canonical CSV to its six-decimal rounding. See the report for remaining
integration and model-validation constraints.
