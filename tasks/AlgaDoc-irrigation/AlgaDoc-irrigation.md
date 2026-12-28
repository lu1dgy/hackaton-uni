# AlgaDoc irrigation water samples

The [Maagrey Asher reservoir catalogue](https://maagreyasher.co.il/דוחות-איכות-קולחים/) lists 13 reservoirs in the cooperative’s [Western Galilee water reuse system](https://maagreyasher.co.il/אודות/). This release covers selected 2026 laboratory reports for all 13. Sampling ran from 12 April to 8 November 2026. As of 28 December, the archive contained **no sample from the last 30 days**.

There are 93 reports, 72 distinct reservoir–date combinations, eight collection dates and 553 numerical results. Two reports on the same date can contain different analytical panels. The publication does not identify independent bottles across panels. The observations describe reclaimed irrigation water. They cannot establish a bloom, biofilm growth, blocked filters or the state of an entire reservoir.

## Coverage by reservoir

| Reservoir | Reports | Dates | Latest collection | Measures available at least once |
| --- | ---: | ---: | --- | ---: |
| Adamit–Shomrat | 7 | 6 | 8 November | 12 |
| Adamit–Aramshe | 4 | 4 | 9 August | 13 |
| Usha | 6 | 4 | 8 November | 12 |
| Afek | 7 | 5 | 8 November | 12 |
| Beit HaEmek | 8 | 6 | 8 November | 12 |
| Ga’aton | 7 | 5 | 8 November | 12 |
| Damon | 8 | 6 | 8 November | 13 |
| Yasur | 8 | 6 | 8 November | 12 |
| Kfar Masaryk | 8 | 6 | 8 November | 12 |
| Lohamei HaGetaot | 8 | 6 | 8 November | 12 |
| HaKoren | 8 | 6 | 8 November | 12 |
| Shlomi | 7 | 6 | 8 November | 12 |
| Shomrat | 7 | 6 | 8 November | 12 |

The selection includes 48 water chemistry reports, 33 effluent quality reports and 12 sodium and chloride reports. It covers July through November where the respective panels were available, plus two April reports for Adamit–Aramshe. It is a selected extract. The operator's annual and reservoir indexes do not always show the same range of dates.

Shared Usha–Maccabi samples are excluded. The Ga’aton group reports with multiple inlet and outlet samples are excluded as well. Adamit–Shomrat, Adamit–Aramshe and Shomrat remain separate records. Romanized names are English display labels. The source links preserve the original spellings.

## Interpreting the fields

- Use `reservoirs[].id` as a local catalogue key. No coordinates, device locations or HydroLAKES identifiers are assigned.
- `latest_date` is the most recent collection day across all panels. The date next to a displayed measure must come from `latest[key].date`. For example, the Afek pH of 8.3 is from 4 October, while its TSS of 18.0 mg/L is from 8 November.
- Each item in `samples` is a distinct lab report. The sample ID, panel, source URL, collection date and reported date are retained. The September effluent certificate for Lohamei HaGetaot leaves its reporting date blank. Missing collection procedures or method identifiers remain null. The latest quantitative value retains its source URL.
- The display string preserves the original decimal precision. A qualifier of `=` indicates a numerical reading. A missing reading is never zero. Six nitrate results carry a limit sign whose interpretation is uncertain in the right-to-left layout. They are listed under `omitted` and excluded from numerical results. An earlier quantified nitrate value may therefore appear under `latest`.
- In the chemistry sheets the laboratory flags certain tests as outside its accreditation scope. The 188 such retained results have `outside_accreditation: true`. A null value makes no accreditation claim. The asterisk in the input evidence file is the source flag.
- Nitrate nitrogen, ammonium nitrogen and Kjeldahl nitrogen are distinct measurements in mg N/L. Do not add them together. No total nitrogen was inferred. Total phosphorus is reported as P. The archive does not provide chlorophyll a, dissolved oxygen or filter operating data. The temperature of a sample upon laboratory receipt is excluded.
- Turbidity was directly reported for Damon on three dates and Adamit–Aramshe on one. TSS is measured in mg/L and turbidity in NTU. Neither is used as a proxy for filter pressure or clogging. BOD5 and COD describe oxygen demand. No filter inlet or outlet pairing is assumed.

## Reproduction

The English package is `AlgaDoc-irrigation.json`. Numerical readings and PDF links are in `AlgaDoc-irrigation-evidence.json`. The compact panel codes are q for effluent quality, w for water chemistry and m for sodium and chloride. The source archive consists of public PDFs. Only reported facts, analytical codes, attributions and links are included here. Maagrey Asher reserves rights to its site. No open license for the laboratory certificates was identified. Consult each linked certificate in full.

From the project root, check the packaged data offline with the Python standard library.

```bash
dir=tasks/AlgaDoc-irrigation
python3 -B "$dir/AlgaDoc-irrigation.py" --verify
```

For independent verification against the original PDFs, use curl and Python with pdfplumber 0.11.9. The downloader processes the 93 files sequentially and reuses the local cache. The verification script checks each original PDF against its SHA-256 and the numerical evidence.

```bash
dir=tasks/AlgaDoc-irrigation
pdfpy="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3"
python3 -B "$dir/AlgaDoc-irrigation-fetch.py"
"$pdfpy" -B "$dir/AlgaDoc-irrigation-pdf.py"
```

On the right-to-left forms, the verification uses physical column positions, Hebrew reservoir names and the exact sample code. It checks collection dates, report dates, measurement units, numerical results and analytical method codes where stated. The adjacent regulatory limits and quantification limits are checked separately. On water chemistry sheets the sodium and chloride mass results and the sodium adsorption ratio are cross-checked against the published equivalent concentrations. The original results are retained without recalculation.

The cache is under `~/.cache/algadoc/parallel/AlgaDoc-irrigation`. To refresh the original PDFs use `--refresh` with the downloader. A changed PDF requires review before accepting new hashes. To rebuild the interface JSON from reviewed evidence, run the build script without `--verify`. Adding future reports requires a new selection and review of the operator’s labels, dates, analytical panels and methods.
