<picture>
  <source media="(prefers-color-scheme: dark)" srcset="design/AlgaDoc-logo/AlgaDoc-logo-inverse.svg">
  <img alt="AlgaDoc" width="230" src="design/AlgaDoc-logo/AlgaDoc-logo.svg">
</picture>

# AlgaDoc · Algal bloom forecasts for water treatment

**Should the shift lead bring the next water sample forward?** Algae can clog intake filters at desalination and freshwater treatment plants. AlgaDoc combines satellite observations, local sampling history and forecasts to flag where an earlier check may help. The operator can inspect the evidence for each location and see when there is too little data to make a call.

[**Open the globe**](https://algadoc.vercel.app/) · [**One-page brief**](docs/AlgaDoc-Jury.pdf) · [**Pitch slides**](docs/AlgaDoc-Pitch.pdf) · [**Results and limitations**](docs/AlgaDoc-evidence.md) · [**Data sources**](docs/AlgaDoc-sources.md)

![AlgaDoc globe showing five dated lake assessments, including Watch at Baikal and Priority at Malawi](docs/images/AlgaDoc-Globe-1440.png)

*Archived checks from 27 December 2026. The live list changes with the availability of usable satellite images.*

## A 90-second tour

1. **Start at sea.** Open [Scripps Pier, California](https://algadoc.vercel.app/AlgaDoc-bloom.html?site=ca-scrippspier). Inspect the local sampling period, likely taxa and evidence behind each percentage. [Coastal waters](https://algadoc.vercel.app/#coastal/tel-aviv) shows the environmental context at a separate location.
2. **Check a lake.** Open [Lake Kinneret](https://algadoc.vercel.app/#kinneret/signal). Read the two week-long outlooks that start 14 and 30 days after issue. Select **Water** to inspect the satellite observation and its date. Compare with [Lake Baikal](https://algadoc.vercel.app/#baikal/signal), where the evidence supports fewer estimates.
3. **See a mistake.** In the [Sainte-Flavie historical test](https://algadoc.vercel.app/AlgaDoc-bloom.html?site=hamp10&archive=1&lead=14&issue=2012-08-06), select **Reveal sample**. The model anticipated a high count but missed which species would dominate. [Inspect the original case](docs/evidence/AlgaDoc-Sainte-Flavie.json).
4. **Review a plant decision.** Try the [intake worksheet](https://algadoc.vercel.app/#outlook/intake) and the [proposed pilot](docs/AlgaDoc-pilot.md). An intake-depth sample and the plant's operating procedure guide any intervention.

## What the team tested

In a retrospective test at **16 coastal stations, one river station and one lake station**, the local model had lower probability error than season alone at **14 of 18 sites** at a 14-day lead. The advantage narrowed at 30 days.

| Lead to target week | Scored station-weeks | High measurements | Unscored windows | Sites beating the seasonal baseline |
| --- | ---: | ---: | ---: | ---: |
| 7 days | 2,311 | 335 | 2,566 | 14 / 18 |
| 14 days | 2,242 | 319 | 2,617 | 14 / 18 |
| 30 days | 2,088 | 277 | 2,728 | 9 / 18 |

Each comparison uses the same scored weeks and the Brier score, where lower is better. Missing outcomes stay unscored. After a previous reading at or below the threshold, the 14-day model beat season alone at **12 of 18** sites. These tests measure water conditions. Avoided filter downtime and savings still require a field trial.

[Station scores](docs/evidence/AlgaDoc-Station-tests.csv) · [Individual weeks](docs/evidence/AlgaDoc-weeks.csv) · [Recalculate the results](tests/AlgaDoc-review.py) · [Independent lake test](docs/AlgaDoc-evidence.md#satellite-outlook)

## What the map covers

The **28 December 2026** release indexes **8,895 lakes and reservoirs**. A likelihood of elevated chlorophyll is available at one or both leads for **1,425** of them. The other **7,470** remain searchable with their coverage gaps. [Browse the outlook](https://algadoc.vercel.app/#outlook) or [inspect a lake response](https://algadoc.vercel.app/api/outlook?lake_id=1414).

| View | What it tells the operator |
| --- | --- |
| Globe | A point's current review priority. Green means routine, amber means watch and red means priority. Explore shows up to five assessed sites. |
| Lake outlook | The probability of unusually high chlorophyll for that water body. A satellite signal alone cannot identify species, certify water quality or establish toxicity. |
| Local species | 46 stations provide local estimates, including 20 lake stations and 26 marine stations. Ten support estimates conditional on high samples. The rest show seasonal occurrence. |
| [Reference library](docs/evidence/AlgaDoc-89-taxa.csv) | Descriptions, dimensions and identification limits for 89 taxa. Every location has its own observation history. |

## Run and verify

For the **offline demo**, extract the full download and open [AlgaDoc-Start.html](AlgaDoc-Start.html) in a browser with WebGL 2. Keep the folder structure intact so the [globe](design/AlgaDoc.html) and its linked pages work together. **Archive** shows historical, dated checks. The [station explorer](design/AlgaDoc-bloom.html) also works offline.

From the repository root, Python 3.11+ can check the reported results with the standard library. With Node.js 20+ available, the second command checks the forecast cards against the underlying catalogue.

```sh
python3 -B tests/AlgaDoc-review.py
node tests/AlgaDoc-algae.cjs
```

[Implementation and checks](docs/AlgaDoc-engineering.md) · [Atlas interface](design/globe/) · [Assessment engine](modules/risk/) · [Evidence files](docs/evidence/)

BGU Climate Hackathon · Water challenge 2.1 · 28 December 2026

The team used ChatGPT and Codex for software development, analysis and presentation preparation. Dataset and image credits are listed in the [data register](docs/AlgaDoc-sources.md) and [slide notes](docs/evidence/AlgaDoc-Sources.txt).
