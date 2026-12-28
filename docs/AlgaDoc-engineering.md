# AlgaDoc · Run the review build

[Start with the demo](../README.md) · [Read the results](AlgaDoc-evidence.md) · [Inspect sources](AlgaDoc-sources.md)

## Open the portable atlas

Download the project, extract it and open `design/AlgaDoc.html` in a browser with WebGL 2. Keep the three HTML files together. The globe uses a dated replay based on the original acquisition times and the Python assessment engine. It displays the date and cannot send live alerts. The marine and lake examples also run in `design/AlgaDoc-bloom.html`.

The satellite outlook is a dated release. The application suppresses forecast windows after they expire. The downloadable [Sainte-Flavie](evidence/AlgaDoc-Sainte-Flavie.json) and [Kinneret](evidence/AlgaDoc-Kinneret.json) examples preserve the issue dates, inputs and observed outcomes used in the pitch.

## Verify the reported figures

Run the following commands from the repository root with Python 3.11+ and Node.js 20+. These checks use the included files and require no network access.

```sh
python3 -B tests/AlgaDoc-review.py
node tests/AlgaDoc-algae.cjs
node tests/AlgaDoc-bloom.cjs
python3 -B -m unittest discover -s modules/risk/tests
```

- The review script groups historical forecasts by station and horizon, checks input and target dates, recalculates Brier scores and counts eligible lakes. It compares the published OLCI summary with the saved audit output.
- The atlas check verifies both horizons across the catalogue, reference taxa and occurrence records.
- The station model check reruns 7,653 predictions. Of these, 6,641 belong to the standard comparison. Another 1,012 belong to the matched HYCOM experiment.
- The assessment tests exercise point identity, observation quality, expiry and missing inputs.

The [geographic audit](evidence/AlgaDoc-accuracy.json) includes input hashes and a fixed bootstrap seed. The full research checkout can rerun it with the NASA POWER file restored from Git LFS, NumPy, SciPy and scikit-learn. Run `python3 -B tests/AlgaDoc-audit/AlgaDoc-accuracy.py`. The command writes a new result beneath `output/AlgaDoc-accuracy/`.

## Run the local service

For live checks use a full repository checkout with Git LFS, Python 3.11+ and a WebGL 2 browser. Some map tiles and live measurements require internet access. The large historical research archives are excluded from ordinary LFS downloads.

```sh
git lfs install --local
git lfs pull --include="modules/outlook/data/AlgaDoc-POWER.zip"
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r design/globe/requirements.txt
python3 -B design/globe/serve_depth.py --port 8123
```

Open [the local atlas](http://127.0.0.1:8123/). To rebuild the three portable HTML files, run `node design/globe/pack.mjs` from the root with Python 3.11+ available as `python3`.

## Where the work lives

| Area | Entry point |
| --- | --- |
| Globe, station view and shoreline indicators | [Browser code](../design/globe/) |
| Measurements and point-level review | [Satellite inputs](../modules/water/) · [Weather](../modules/weather/) · [Risk engine](../modules/risk/) |
| Lake forecasts | [Outlook models](../modules/outlook/) |
| Station replay and species estimates | [Station model](../design/globe/AlgaDoc-bloom-model.js) · [Species methods](../design/globe/AlgaDoc-algae.js) |
| Release evidence | [Review tables](evidence/) · [Catalogue audit](../tests/AlgaDoc-audit/) |
| Hosting | [Release procedure](../deploy/AlgaDoc/AlgaDoc-release.md) · [Generated site](../AlgaDoc-site/) |
| Earlier versions | [Team handovers](../AlgaDoc-archive/handovers/) |

The hosted API serves read-only measurements. For a station assessment it returns the exact weather and satellite inputs used by that calculation together. The browser verifies location, source times, validity and status before colouring the marker. Failed or expired assessments leave Explore. Search and saved locations remain available.

## Release checks

Run `python3 -B tests/AlgaDoc-audit/AlgaDoc-endpoints.py` to exercise the bundled catalogue responses locally. Run `python3 -B tests/AlgaDoc-audit/AlgaDoc-coverage-audit.py` to recompute coverage. These checks do not establish that external data providers are online.

With Playwright for Node.js and Google Chrome installed, test the offline interface and the hosted transport separately. The transport test supplies deterministic observations so every status transition is reproducible.

```sh
node tests/AlgaDoc-species-ui.cjs
node tests/AlgaDoc-overview-ui.cjs
node tests/AlgaDoc-lake-status.cjs http://127.0.0.1:8123/
```

Reference data, maps, photographs and fonts retain their respective terms. See the [source register](AlgaDoc-sources.md), [slide credits](evidence/AlgaDoc-Sources.txt) and [font licenses](../design/globe/fonts/).
