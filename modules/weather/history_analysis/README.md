# AlgaDoc — retrospective weather context (parallel starter)

**Independent work branch:** `yasha-history-analysis`, based on yasha
`03c4d7a6d77e46856c1c562c18e13256cc539cdf`. Risk checked against ilya
`bf30dbd281749652bf3aa7c5ecaeafc23c66ff28`. Task: AlgaDoc-yasha.md (27 Dec 2026).

This package is a read-only consumer of the exact upstream hourly
`AlgaDoc-weather.csv` contract. It does not download ERA5 or IOLR, write their
CSV files, modify WeatherService/its live or fallback paths, or touch Ilya's
module. The other parallel task owns acquisition, IOLR parsing, canonical
window CSV and their validation. No real historical dataset has been obtained
or validated in this branch yet.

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
  field. Sparse years are not silently treated as representative; they remain
  visible in counts. No minimum-years threshold was imposed for this starter.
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
# With separate checkout of Ilya's tree:
ALGADOC_ILYA_ROOT=/path/to/ilya-checkout python -m unittest discover -s tests -v
```

49 tests passed with the optional real-risk compatibility test enabled:
37 unchanged weather tests + 12 historical tests (synthetic hourly data).
42 tests passed separately in Ilya's unmodified source at the pinned commit.
On Ilya's actual stored Kinneret input, analyze returned routine/archive,
weather coverage 100%, high quality; the risk and diagnostics were identical
with the additional context. The synthetic history used for that test is at
the actual fixture's coordinates, not purported real Tal A measurements.
Test also verifies that late receipt is rejected by the risk engine.

Offline checks include leap day, 8,784/26,304 synthetic hourly positions and
padding, precipitation after cutoff, partial hours/timezones, field and row
gaps, duplicate rows, adjacent sites/cells, calm/wraparound direction,
prior-year-only reference and weighting, zero versus missing, CLI batch and
read-only input, context attachment and exact site identity.

## Next step

After the parallel acquisition commit lands on yasha, combine this isolated
branch with that work (do not merge main without approval). Verify actual
hourly CSV integration with real 2020 and 2018–2020 data, run the actual 157
IOLR dates via the batch interface, compare canonical windows, summarize
coverage and baseline sample counts, and connect Robert's matched site events.
Do not claim the synthetic controls validate actual data quality. Confirm
the historical UI field and seasonal baseline methodology with teammates.
