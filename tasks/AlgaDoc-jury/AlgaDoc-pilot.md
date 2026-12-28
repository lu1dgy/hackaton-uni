# AlgaDoc · A local trial before irrigation

[Open the shift log](https://algadoc.vercel.app/AlgaDoc-operator.html#pilot) or use [the offline copy](../../design/AlgaDoc-operator.html). The app keeps entries in the current tab. Export before closing or reloading it. A saved JSON can contain operational information. Keep it on an approved device and use anonymous intake codes.

## Agree on the measurement first

Choose one intake, a fixed sampling depth and a local review level with the duty operator. Write down the measurement method, matching window, routine schedule and what counts as a completed review. Keep the usual operating procedure. A separate observer records the time the routine process detects a change without using the AlgaDoc signal. Leave that field blank when independent timing cannot be established.

Record every eligible irrigation start, including shifts without a warning. Use the actual start time. Record when a request reached the shift, when an independent check noticed a change and when review finished. Keep an interruption without an actual start in the site's incident log. Excluding cancellations from comparisons can bias the apparent benefit.

Use one row per site, intake and start. Record the four outcomes separately. A chlorophyll exceedance uses the agreed site threshold. Confirm a bloom only with appropriate local evidence. Enter toxins only from an assay and a blockage only from a maintenance record. Unknown and no are distinct.

## Check historical sensor data before the pilot

[Test a sensor against your shift schedule](https://algadoc.vercel.app/AlgaDoc-operator.html#sensorReplay) runs in the browser. Use **Run the USGS example** to reproduce the raw-water comparison. With the Chicago clock, daily review at 07:00, a one-hour delay and a two-hour check, the 08:00 scenario favours the request on six of eight comparable events. At 14:00, both paths fit all eight. Try four daily reviews. This changes the comparable set to 24 events with zero median advantage. All scenarios use the same intake and archive.

Choose **Save example CSV** for the file format. For a local trial, use a quality-controlled chlorophyll fluorescence channel in RFU with one measurement method and depth. Keep missing hours out of the file. Select the site time zone and document the usual shift and irrigation times before viewing the result. Requests refer to sensor changes already underway. A positive result does not establish the presence of algae. The archive’s first eligible year sets a local threshold. The evaluation uses subsequent years, with no interpolation.

**Save simulation and event times** creates a local JSON report of the assumptions, excluded events and UTC times. Keep it separate from the pilot’s observed shift log. The example data come from [USGS station 072632996](https://waterdata.usgs.gov/monitoring-location/USGS-072632996/). The [comparison protocol](../AlgaDoc-alerts/AlgaDoc-intake-protocol.md) and [deadline study](../AlgaDoc-alerts/AlgaDoc-irrigation-time.md) describe the assumptions. To reproduce the packaging and compare the JavaScript results with the Python analysis, run `python3 -B tasks/AlgaDoc-alerts/AlgaDoc-sensor.py` and `node tests/AlgaDoc-sensor.cjs` from the repository root.

## Measure effort and cost

If available, enter the time, pressure drop in kPa and concurrent flow in m³/h. Compare pressures only under matched conditions, including flow, equipment and maintenance state. A pressure increase alone cannot identify algae. Enter metered backwash volume in m³, unplanned downtime in minutes and extra trips. Only measured zeroes should be entered as zero. Do not count a shared incident on multiple rows.

Choose **Save JSON**. To continue, select **Restore or merge saved shifts**. Identical records count once, conflicting copies stop the import and existing rows stay intact. Times are stored in UTC and shown in the device’s time zone. Use the original time zone if entering a local time from a different site. For an ambiguous clock change, confirm the UTC time before recording the shift. Imported durations are recalculated from timestamps. The software cannot certify a source log.

## Decide what to report

The saved file includes a separate `results_by_intake` entry for each site and intake code. AlgaDoc recomputes the summary from the individual shifts on restore. Use these three comparisons together.

* **Detection time.** For shifts with both times, subtract request receipt from routine detection. A positive median means earlier notice. Keep ties, late notices and unpaired counts visible. An earlier notice can still arrive after irrigation starts.
* **Advance notice of high chlorophyll.** Include shifts with both a known request status and a matched local test. Only requests strictly before the start count as early. Precision measures the fraction of early requests with a confirmed local exceedance. Recall measures the fraction of local exceedances with an early request. Each fraction is undefined when its denominator is zero. Show missing results separately.
* **Completed review.** A review completed exactly at the start meets the deadline with no time to spare. Missing completion times stay unknown. These measurements describe the recorded shifts and cannot prove how much water, labour or downtime a warning saved.

Use the on-time count over shifts with known completion, alongside the number with missing completion. For independent pairs report both the time difference and the number of pairs. Show false requests and misses only for shifts with both request status and matched water evidence. Review missing cases, work and downtime together with the operator. Report each intake separately.

These logs establish what happened. To estimate a benefit, agree on a comparison period or matched shifts before starting. Keep an independent record of skipped irrigation and incident costs. Do not infer a prevented blockage from a warning or a before-and-after change alone.
