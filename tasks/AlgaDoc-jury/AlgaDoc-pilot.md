# AlgaDoc · A local trial before irrigation

[Open the shift log](https://algadoc.vercel.app/AlgaDoc-operator.html#pilot) or use [the offline copy](../../design/AlgaDoc-operator.html). The app keeps entries in the current tab. Export before closing or reloading it. A saved JSON can contain operational information. Keep it on an approved device and use anonymous intake codes.

## Agree on the measurement first

Choose one intake, a fixed sampling depth and a local review level with the duty operator. Write down the measurement method, matching window, routine schedule and what counts as a completed review. Keep the usual operating procedure. A separate observer records the time the routine process detects a change without using the AlgaDoc signal. Leave that field blank when independent timing cannot be established.

Record every eligible irrigation start, including shifts without a warning. Use the actual start time. Record when a request reached the shift, when an independent check noticed a change and when review finished. Keep an interruption without an actual start in the site's incident log. Excluding cancellations from comparisons can bias the apparent benefit.

Use one row per site, intake and start. Record the four outcomes separately. A chlorophyll exceedance uses the agreed site threshold. Confirm a bloom only with appropriate local evidence. Enter toxins only from an assay and a blockage only from a maintenance record. Unknown and no are distinct.

## Measure effort and cost

If available, enter the time, pressure drop in kPa and concurrent flow in m³/h. Compare pressures only under matched conditions, including flow, equipment and maintenance state. A pressure increase alone cannot identify algae. Enter metered backwash volume in m³, unplanned downtime in minutes and extra trips. Only measured zeroes should be entered as zero. Do not count a shared incident on multiple rows.

Choose **Save JSON**. To continue, select **Restore or merge saved shifts**. Identical records count once, conflicting copies stop the import and existing rows stay intact. Times are stored in UTC and shown in the device’s time zone. Use the original time zone if entering a local time from a different site. For an ambiguous clock change, confirm the UTC time before recording the shift. Imported durations are recalculated from timestamps. The software cannot certify a source log.

## Decide what to report

Use the on-time count over shifts with known completion, alongside the number with missing completion. For independent pairs report both the time difference and the number of pairs. Show false requests and misses only for shifts with both request status and matched water evidence. Review missing cases, work and downtime together with the operator. Report each intake separately.

These logs establish what happened. To estimate a benefit, agree on a comparison period or matched shifts before starting. Keep an independent record of skipped irrigation and incident costs. Do not infer a prevented blockage from a warning or a before-and-after change alone.
