# AlgaDoc · External check on additional GLCD250-MOD lakes

**Question.** Can the existing daily alert model identify new crossings on more lakes than were available for its development? The task is early notice before a satellite chlorophyll threshold crossing. It is separate from the hourly intake test, field identification of algae, toxins or recorded filter failures.

Keep the [original protocol](AlgaDoc-protocol.md), time cutoff, features, model fitting years, calibration year and alert thresholds unchanged. Freeze the models in [AlgaDoc-replay.json](AlgaDoc-replay.json) from commit 7452cd2, trained using the archive at f43cb80. Use only GLCD250-MOD from 7452cd2, retaining the same data quality checks. Exclude every ID in the original ZIP, even those not previously eligible. Never tune on these additional lakes.

Primary test on 2023–24 observations from new lakes in five-degree cells entirely absent from fitting and calibration. Secondary test on new lakes in cells that contributed to fitting or calibration. A cell represents the same geographic grouping as in the original study. Report the numbers of distinct cells and lakes. Estimate one, two and three calendar days ahead separately with a three-day delay and a zero-delay sensitivity. Report every setting, including inconclusive results. These dates do not establish delivery times.

Use the frozen model with recent observations and trend as the primary method. Compare with a seasonal model and a last-reading model on identical eligible rows. Count abstentions as misses for verified crossings. Retain unverifiable requests as unknown. Report the distribution of probability error differences by geographic cell as in the original study. Define a positive result only when the block bootstrap 95% interval for seasonal minus trend Brier error excludes zero on the positive side. A positive result alone does not justify operational use. No separate model is selected on these data.

Data from Yang et al., [GLCD250-MOD](https://doi.org/10.5281/zenodo.22912781), CC BY 4.0. AlgaDoc extracted lake-day series and calculated these historical comparisons.
