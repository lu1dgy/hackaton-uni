# Test report — Weather Module 1.1.0

- Unit tests: **9 passed, 0 failed**.
- Covered: shared output contract, offline persistence, preservation of last good snapshot, input validation, missing saved data, Open-Meteo parsing and malformed payload.
- Command: `python -m unittest discover -s tests -v`.
- Live API smoke test: **not verified** because outbound DNS/network access to `api.open-meteo.com` was unavailable in the build environment.
