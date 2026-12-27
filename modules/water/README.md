# AlgaDoc — Water Module

## Description

The Water module retrieves Sentinel-2 L2A satellite
observations using the Earth Search STAC API.

It calculates the Normalized Difference Chlorophyll
Index (NDCI) for a 100 × 100 m water area.

## Features

- Automatic satellite imagery search by coordinates.
- Water and invalid pixel filtering.
- NDCI calculation.
- Up to two valid observations from different dates.
- SQLite caching.
- Live and historical modes.
- JSON input and output.
- Missing data handling.

## Installation

Python 3.11+ is required.

```bash
pip install -r modules/water/requirements.txt
```

## Usage

Run the following commands from the repository root.

### Live mode

```bash
python modules/water/water.py modules/water/request.json
```

### Historical mode

```bash
python modules/water/water.py modules/water/request.json --historical
```

Every historical request requires `as_of` with a timezone. For a batch, all
entries are checked before reading the archive; a missing date produces an
input error identifying the entry, rather than a `KeyError` traceback.
`requests.json` contains live inputs without dates, so use
`requests.archive.json` for a dated batch example.

```bash
python modules/water/water.py modules/water/requests.archive.json --historical
```

Historical mode reads only the local SQLite archive. A clean installation
returns empty observations with an explanation. It does not reconstruct data
that was unavailable at `as_of`. `observed_at` is the capture time and
`available_at` remains the first receipt time; neither is backdated.

### Multiple reservoirs

```bash
python modules/water/water.py modules/water/requests.json --output modules/water/results.json
```

## Data source

Copernicus Sentinel-2 L2A via Earth Search.

No API key is required.

## Testing

The module has been tested on nine lakes, a land
location, repeated requests and historical queries.

```bash
python -B -m unittest discover -s modules/water/tests -v
python -B modules/water/tests/build_examples.py
```

The tests use temporary databases and mocked network responses. The generated
examples are explicitly marked `simulation`; `checks_results.json` is the
unmodified team capture of the corrected control points, not a new live run.

## Source diagnostics (proposed for Sasha's integration)

The server's live entry point is `water.py:refresh_water`. `water(point)` reads
the archive. Existing response fields remain; live responses add:

| Field | Values and meaning |
| --- | --- |
| `source_status` | `available`: search succeeded and scenes were read; `unavailable`: search failed or returned invalid data; `degraded`: search succeeded, but some scenes could not be read |
| `empty_reason` | Present only for a successful search with no observations: `no_scenes`, `filtered_out`, or `read_errors` |
| `errors` | Array of `{stage, code, scene_id?}`; stage is `search` or `scene` |

`unavailable` does not claim that no usable scenes exist. `filtered_out` is a
valid empty result, including land and other locations rejected by the water
and quality filter; it does not assert that a point is definitely land.
An old response without `source_status` has unspecified source health.

Two ready-to-review UI fixtures are in `examples/water_source_unavailable.json`
and `examples/water_valid_empty.json`. They are simulations. The field names
still require agreement with Sasha and validation in the full server; that
server is not part of this branch or the supplied handoff kit.

`examples/water_live_checks.json` contains an actual successful run on
2026-12-27 at 19:58 UTC: two Erie observations and a valid filtered empty
selection at `land-check`, both without errors. See `HANDOFF-RU.md` for the
verification results and remaining integration steps.

On Windows, rasterio 1.4.4/GDAL failed to read the CA certificate from a
virtual environment whose path contained Cyrillic characters. The live check
passed using a virtual environment in an ASCII path; project files may stay
in their original directory.

## Limitations

- Satellite observations depend on image availability
  and quality.
- NDCI represents a local water area, not the entire lake.
- NDCI alone does not confirm algal blooms or toxins.
- Historical mode uses previously cached observations.
- Live mode updates the request evaluation time.
- Missing observations are returned as an empty array.
