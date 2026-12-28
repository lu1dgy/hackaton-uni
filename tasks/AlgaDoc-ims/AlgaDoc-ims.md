# AlgaDoc · IMS regional observation check

Run `python3 tasks/AlgaDoc-ims/AlgaDoc-ims.py` in a local terminal with Requests. Provide the approved IMS token only at the hidden prompt. Read-only calls go to the official IMS station registry and a maximum of eight active regional station records. No raw responses or secrets are saved. The output lists station labels, times, age and the channel names that passed instrument checks. A station name does not establish a reservoir association.

The local screen accepts values marked valid, with status 1 and finite numeric results. Future and older-than-90-minute records are excluded. This age limit is a project screening rule. The observations are outside the water model. They describe local weather and cannot establish water quality, a bloom, exposure or a filter incident.

See [IMS service and conditions](https://ims.gov.il/he/ObservationDataAPI) and [API documentation](https://ims.gov.il/sites/default/files/2025-06/API_Explantion_he_v3_1.pdf). Check applicable terms before redistribution.
