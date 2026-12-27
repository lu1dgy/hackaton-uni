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

## Limitations

- Satellite observations depend on image availability
  and quality.
- NDCI represents a local water area, not the entire lake.
- NDCI alone does not confirm algal blooms or toxins.
- Historical mode uses previously cached observations.
- Live mode updates the request evaluation time.
- Missing observations are returned as an empty array.