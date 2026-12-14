# Review fixes — exact administrative pins and historical source selection

Scope: Silver transformation, Gold staging/release evidence and approved-history
baseline. Existing feature checkout and unrelated changes preserved. No new
dependency, migration, commit, push, deployment or production crawl.

## Historical administrative pin

Reproduced against the dedicated PostGIS instance and a real local PyIceberg
SqlCatalog: Bronze admin snapshot A covered a POI, while live current admin B
moved its boundary away. Silver supplied A's source pins but classified through B
and failed its DQ failure-ratio gate. RED: the focused historical-admin test failed
at that real DQ gate. After the fix it passed (1 passed, 17.88s).

`pinned_admin_rows` reads content exclusively from the exact raw-admin snapshot.
Serving is queried only for identity `(unit_code, version) -> id`. Names,
normalization, parent codes and geometry come from pinned Bronze, with effective
intervals/currentness derived from versions present in that snapshot. Missing
identities or an empty administrative snapshot fail explicitly. Legal reference
is absent from the Bronze contract, so staging preserves NULL instead of borrowing
a later live value.

Silver uses the newest effective version of each pinned province and commune.
A unique commune match retains its own ID and parent province code; missing or
ambiguous commune geometry quarantines the POI and the existing DQ threshold
preserves approved Silver. Four communes in the approved national asset still
lack polygons; no polygon or bbox fallback was fabricated.

## Historical source selection and immutable evidence

Silver accepts the ingestion job's `source_filter` and independently validates
its exact snapshot, source, province, `[start, end)` source-updated timestamps,
and sorted selected ingestion IDs before collapsing source versions. A later
version of the same identity in the same snapshot cannot replace the selection.
Historical reads also exclude aliases carried from newer current Silver heads.
The filter is carried in DQ/schema evidence and all Gold gate evidence, included
in the hashed manifest, and checked against actual pinned mapping ingestion IDs.

The unit regression builds the newer POI first, then selects the earlier version
from the same Bronze snapshot; it asserts the earlier name and absence of future
aliases. Altered ingestion ID selections fail. The live historical-admin test
also has old/new POIs in the same snapshot and asserts the old Gold POI and exact
manifest filter.

Scoped historical manifests are query-only; the root-owned serving gate rejects
publishing them as the national active release. This fix does not implement
composition of scoped historical results into the national serving dataset.
The existing national volume gate can additionally reject a small scoped build
when a larger active release already exists.

## Gold inputs and history

Gold requires all five explicit source snapshot IDs. Staging never reads current
administrative content or live source licenses/approval flags: source licenses
come from pinned Silver mappings and actual approved/active registry metadata
captured in both Silver gate evidence. Source database IDs remain identity-only
lookups for strict Bronze lineage. DQ/schema bind the two raw sources they
actually consume; analytics refresh may pin newer event/quarantine snapshots.

History is read from the active validated release manifest, or, before the first
publication, the newest timestamped complete validated manifest. Unapproved or
partially written current Gold table heads do not supply history. Root separately
owns atomic serving-pointer restoration and the scoped-publication gate.

## Executed verification

- `DUCKDB_EXTENSION_DIRECTORY=/tmp/tripmind-phase2-duckdb GOLD_PHASE2_DATABASE_URL=postgresql://phase2@127.0.0.1:35433/phase2 PHASE2_DQ_DSN=postgresql://phase2@127.0.0.1:35433/phase2 .venv/bin/python -m pytest tests/integration/test_gold_release_phase2.py tests/integration/test_phase2_quarantine_replay.py -q -x`
  → **7 passed, 19 warnings, 124.49s**, including the existing real dbt/release,
  restore, serving atomicity, lineage, and quarantine replay paths. This run
  preceded the final additional source-selection/head-poison/commune assertions.
- `.venv/bin/python -m pytest tests/unit/test_silver_current_state.py tests/unit/test_silver_dq_gate.py tests/unit/test_gold_release.py -q -x`
  → **23 passed, 18 warnings, 10.27s**; the same-snapshot filter assertions are
  additionally covered by the later Silver DQ/Gold release run, **20 passed,
  15 warnings, 8.26s**.
- Targeted Ruff on the four implementation files and their four test files:
  **All checks passed**. Compileall of the four implementation files: **exit 0**.
- `git diff --check`: **exit 0**. Inspected relevant implementation/test hunks.

Tests use scratch PostgreSQL schemas (retained for evidence), local Iceberg
metadata/Parquet and the existing pinned native DuckDB extensions. This is not
proof of a deployed REST catalog/MinIO cluster or national production readiness.
Warnings are upstream PyIceberg empty overwrite/deprecation and GX/Marshmallow
notices, not ignored failures. Final focused verification results follow below.

Final focused command:
`DUCKDB_EXTENSION_DIRECTORY=/tmp/tripmind-phase2-duckdb GOLD_PHASE2_DATABASE_URL=postgresql://phase2@127.0.0.1:35433/phase2 .venv/bin/python -m pytest tests/integration/test_gold_release_phase2.py::test_historical_admin_snapshot_controls_silver_and_gold tests/integration/test_gold_release_phase2.py::test_gold_history_ignores_unapproved_table_heads tests/integration/test_gold_release_phase2.py::test_pinned_commune_geometry_and_missing_geometry_quarantine -q -x`
→ **3 passed, 9 warnings, 43.80s**. Historical Gold old-name/filter assertion,
ignoring poisoned unapproved Gold table heads, exact commune assignment and
missing-commune-polygon quarantine with unchanged Silver snapshot all passed.
Final targeted unit rerun: **23 passed, 18 warnings, 9.89s**.
