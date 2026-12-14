# DE-3-03 implementation plan

Goal: parse actual OSM optional attributes safely at the existing Silver boundary.
Architecture: a pure `attribute_parser.py` normalizes values; Silver handles DQ/quarantine as before.
Tech stack: Python 3.12 standard library, pytest, existing PostGIS/MinIO/Iceberg and Airflow.
Spec: [spec.md](spec.md). Work on the existing authorized delivery branch; preserve user files.

- [x] Add `tests/unit/test_attribute_parser.py`: literal weekday/clock/price expectations and NULL cases; run red.
- [x] Add `pipelines/tripmind_de/attribute_parser.py`: ordered weekly rules, exact VND and payload extraction.
- [x] Integrate `parse_destination_attributes(payload)` in `silver_transform_dq.py`; missing attributes stay UNVERIFIED.
- [x] Add live `tests/integration/test_attribute_parser_e2e.py`: nested OSM, legacy data, quarantine, NULL and replay.
- [x] Run focused unit/live tests, actual Silver Airflow task and `make PYTHON=.venv/bin/python verify test`.
- [x] Fresh review and hunk-by-hunk inspection; reproduce and fix the mixed-envelope finding.

Delivery: commit only scoped files/spec, push, wait for hosted CI, then record
DE-3-03 completion/evidence in the existing Google Sheet. Delivery outcomes belong
in that tracker; the following evidence records the local implementation gate.

Review focus: bool-as-int; overflow; ambiguous currency; partial holiday schedules; verified source with missing optional data.
No dependency installation, SQL edits, calendar evaluation, exchange rates or automatic source claims.
