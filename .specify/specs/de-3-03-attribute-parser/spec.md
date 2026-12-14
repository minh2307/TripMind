# DE-3-03 — Opening hours and integer VND

Goal: carry supported, explicit source hours/prices through Bronze → Silver without fabricated defaults.
Scope: pure standard-library parsers and their existing Silver caller; no SQL/dependency changes.
Approach: normalize a conservative OSM subset, retaining ordered rules and original text.
A full OSM evaluator needs holiday/calendar data and is outside this task; unknown syntax stays NULL.
Contract: `parse_opening_hours(value) -> dict | None`; JSON has raw, timezone and ordered rules.
Each rule has OSM weekday codes, state open/closed and intervals with start/end/ends_next_day.
AC1: parse 24/7, daily clock ranges, weekday lists/ranges, split hours, closures and overnight ranges.
AC2: reject invalid clocks and unsupported holidays/seasons/comments atomically; never return partial hours.
AC3: accept existing Bronze `{daily: ...}` / `{raw: ...}` envelopes and nested OSM tags.
AC4: `parse_vnd_price(value, currency_required=False) -> int | None` returns exact nonnegative BIGINT VND.
Support plain VND integers, consistently grouped thousands, explicit VND/đ/₫ and explicit free labels.
OSM charge requires currency; foreign currency, fractions, ranges, units and conditions remain NULL.
AC5: missing/unparseable attributes remain NULL/UNVERIFIED (except existing STALE policy); never infer 0/24/7.
Explicit fee=no can yield zero; contradictory/conditional OSM fees remain NULL.
AC6: invalid typed normalized prices still quarantine; reject bool, float, negative and BIGINT overflow.
AC7: keep deduplication, lineage, writes, source priority and existing nullable storage types intact.
Verification: fail-first unit tests + real PostGIS/Iceberg roundtrip, Silver Airflow task, make verify/test and hosted CI.
Sources: https://wiki.openstreetmap.org/wiki/Key:opening_hours and https://wiki.openstreetmap.org/wiki/Key:charge
