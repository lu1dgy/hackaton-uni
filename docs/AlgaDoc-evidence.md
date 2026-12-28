# AlgaDoc · How much warning did the data provide?

[Overview](../README.md) · [One-page brief](AlgaDoc-Jury.pdf) · [Source register](AlgaDoc-sources.md) · [Field pilot](AlgaDoc-pilot.md)

The practical question is whether an operator should take an earlier sample at the intake. In a documented 2008 bloom at Fujairah 1, backwash intervals for granular media filters fell from 24 hours to two. This example illustrates the operational problem. It predates AlgaDoc. [IOC-UNESCO case study, printed page 280](https://www.vliz.be/imisdocs/publications/310449.pdf#page=278)

## Three different questions

| Question | Evidence | What the result means |
| --- | --- | --- |
| Has the surface changed near this point? | Sentinel-2 observations that pass the water and image-quality checks | A review priority for the sampled area. See [the rules](../modules/risk/config.json). |
| Will chlorophyll be unusually high in this lake? | Lake-specific history and, where supported, recent satellite or environmental inputs | A probability for the seven-day window starting 14 or 30 days after issue. |
| What will the station measure? | Earlier samples from that station and its own method | A local threshold forecast. When sufficient composition data exist, AlgaDoc can suggest which organisms to check for. |

A plant can have a routine surface check today and a high outlook two weeks ahead. The indicator and the forecast answer different questions. An operator still needs a sample at intake depth to assess conditions there.

## Station tests

We held later observations back for evaluation. A regularized logistic model used earlier information, including the seasonal pattern, the last available measurement and its age. Each target was the first available sample in a seven-day window. The measured quantity and threshold depend on the station. A missing measurement stays unscored.

The table compares forecasts on the **same weeks at each station**. The Brier score is the mean squared difference between the forecast probability and the outcome, coded as one for a high measurement and zero otherwise. Smaller scores are better. A win counts one station, irrespective of how many weeks that station supplied.

| Lead | Scored weeks | High | No matched outcome | Lower error than season | Lower error than last status |
| --- | ---: | ---: | ---: | ---: | ---: |
| 7 days | 2,311 | 335 | 2,566 | 14 / 18 | 18 / 18 |
| 14 days | 2,242 | 319 | 2,617 | 14 / 18 | 18 / 18 |
| 30 days | 2,088 | 277 | 2,728 | 9 / 18 | 18 / 18 |

**New rises are harder.** Of the 2,242 weeks scored at 14 days, 1,898 followed a reading at or below the threshold. In 190 of those windows the next sample was high. On this subset the model beat the seasonal baseline at 12 of 18 stations. This subset matters to an operator who already knows about elevated counts.

**Marine current experiment.** In four Florida comparisons with adequate data, adding HYCOM currents improved on a temperature model at two sites. The local-only model had a lower error than the combined model at all four. The experiment is reported separately from the 18 standard series. [Paired ocean results](evidence/AlgaDoc-Ocean-and-station-scores.csv)

[54 station tests](evidence/AlgaDoc-Station-tests.csv) · [Individual weeks, including separate HYCOM trials](evidence/AlgaDoc-weeks.csv) · [Reproduction script](../tests/AlgaDoc-review.py)

## Two forecasts with known outcomes

Both examples start from an already elevated reading. They test persistence and composition, so neither demonstrates advance detection of a new bloom.

| Archived case | Forecast made with earlier data | Later sample |
| --- | --- | --- |
| [Lake Kinneret, Israel](evidence/AlgaDoc-Kinneret.json) · issued 26 March 2012 | 97% chance of high biomass for 9–15 April, versus 39% for season alone. Conditional on a high reading, the model allocated 93% of biomass to *Peridinium*. | On 15 April biomass was high and *Peridinium* accounted for about 96%. |
| [Sainte-Flavie, Canada](evidence/AlgaDoc-Sainte-Flavie.json) · issued 6 August 2012 | 75% chance of a high count for 20–26 August, versus 32% for season alone. The model expected *Pseudo-nitzschia seriata* to lead. | The 23 August count was high. *Pseudo-nitzschia pungens* accounted for about 87% of the five monitored taxa. |

At Sainte-Flavie the model matched the leading category in **19 of 50** high samples at a 14-day lead. That error rate is a reason to check composition locally. Neither the satellite estimate nor a taxon name establishes toxin concentration.

## Satellite outlook

The 28 December 2026 catalogue indexes 8,895 lakes and reservoirs. Its target is the median of available daily chlorophyll-a estimates during the target week, compared with the water body's 80th percentile of daily estimates for the same product in 2002–2016.

| Target window | Lakes with estimates | Lakes without estimates |
| --- | ---: | ---: |
| 11–17 January 2027 · +14 | 1,392 | 7,503 |
| 27 January–2 February 2027 · +30 | 1,376 | 7,519 |

There are 1,343 lakes with both estimates, 82 with only one and 7,470 with neither. The point layer, satellite outlook and station tests have different coverage. [Coverage audit](evidence/AlgaDoc-coverage.json) · [Catalogue responses checked locally](evidence/AlgaDoc-endpoints.json)

**Geographic test.** The frozen Sentinel-3 OLCI model was evaluated on 2022 observations from 29 geographic blocks excluded from training. The study compares the satellite model with the seasonal baseline on matched weeks. These numbers apply to this subset.

| Lead | Lakes | Scored weeks | Seasonal Brier | OLCI Brier | Relative reduction | 95% interval for absolute reduction |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 14 days | 127 | 600 | 0.17242 | 0.16625 | 3.6% | +0.00069 to +0.01217 |
| 30 days | 110 | 480 | 0.16884 | 0.16207 | 4.0% | −0.00035 to +0.01519 |

We resampled geographic blocks 3,000 times. The 30-day interval includes zero, so a benefit at that horizon remains uncertain. At 14 days, 121 of 600 weeks contained only one observed day. At 30 days, 112 of 480 weeks had this limitation. The [audit output](evidence/AlgaDoc-accuracy.json) includes a sensitivity check requiring two days and a calibration breakdown.

## How to interpret species estimates

The [reference library](evidence/AlgaDoc-89-taxa.csv) describes 89 taxa. A separate occurrence dataset has 6,676 dated records for 20 taxa in 379 water bodies. A record establishes an observation at its own place and time.

The local station view includes 20 lake stations and 26 marine stations. At ten, sufficient local history supports estimates conditional on high samples. At the other 36 the interface reports seasonal occurrence. These are distinct from the historical composition tests above. Several taxa may occur together, so their occurrence percentages can add up to more than 100%.

[Lake Zurich](https://algadoc.vercel.app/AlgaDoc-bloom.html?site=zurich) and [Scripps Pier](https://algadoc.vercel.app/AlgaDoc-bloom.html?site=ca-scrippspier) illustrate the local evidence. The [source register](AlgaDoc-sources.md) lists datasets and identification limits.

## What remains to prove

The next test needs a water-treatment partner. Run the forecasts alongside routine checks and log sampling time, laboratory confirmation, false alarms, missed events, extra tests and pressure loss at matched flow. Only paired plant records can support claims about operational benefits. [Read the pilot protocol](AlgaDoc-pilot.md).
