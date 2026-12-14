"""Contract failure must retain the previously approved Iceberg snapshot."""

import pytest

from pipelines.tripmind_de.contracts import BreakingSchemaError, validate_bronze_schema_compatibility
from pipelines.tripmind_de.lakehouse import read_table_rows
from test_silver_current_state import MetadataConnection, bronze, silver  # noqa: F401
from pipelines.tripmind_de import silver_transform_dq as job
from pipelines.tripmind_de.settings import get_pipeline_settings


def test_nine_bad_of_ten_preserves_previous_snapshot_and_failed_evidence(silver):  # noqa: F811
    db = MetadataConnection()
    job.run_silver_transform_and_dq(db, get_pipeline_settings(), bronze_override=[bronze()])
    before = {t: silver.load_table(t).current_snapshot().snapshot_id for t in (
        'silver.destinations', 'silver.destination_aliases', 'silver.destination_source_mappings')}
    rows = [bronze(record=f'node:{i}', lat=0 if i < 9 else 16.06) for i in range(10)]
    with pytest.raises(ValueError, match='failure ratio'):
        job.run_silver_transform_and_dq(db, get_pipeline_settings(), bronze_override=rows)
    assert {t: silver.load_table(t).current_snapshot().snapshot_id for t in before} == before
    assert len(read_table_rows(silver, 'quarantine.poi_quarantine')) == 9
    with pytest.raises(ValueError):
        job.run_silver_transform_and_dq(db, get_pipeline_settings(), bronze_override=rows)
    assert len(read_table_rows(silver, 'quarantine.poi_quarantine')) == 9


@pytest.mark.parametrize('field,value', [('source_record_id', 12), ('raw_payload_json', '[]'),
    ('collected_at', 'yesterday'), ('latitude', True), ('longitude', float('nan'))])
def test_full_bronze_type_gate(field, value):
    with pytest.raises(BreakingSchemaError):
        validate_bronze_schema_compatibility([{**bronze(), field: value}])


def test_contract_silver_required_type_missing_and_real_ge_failure():
    from pipelines.tripmind_de.contracts import validate_silver_schema, run_silver_expectations, load_silver_contract
    contract = load_silver_contract(get_pipeline_settings())
    with pytest.raises(BreakingSchemaError):
        validate_silver_schema([{'canonical_name': 'x'}], contract)
    row = {c['name']: None for c in contract['schema']['columns']}
    # GE must execute configured non-null/range/set rules and expose actual failure.
    result = run_silver_expectations([row], contract)
    assert result['success'] is False
    assert result['statistics']['unsuccessful_expectations'] > 0


def test_exact_thirty_percent_is_allowed_and_persisted_pass_reflects_gate(silver):  # noqa: F811
    rows = [bronze(record=f'node:{i}', lat=0 if i < 3 else 16.06) for i in range(10)]
    result = job.run_silver_transform_and_dq(MetadataConnection(), get_pipeline_settings(), bronze_override=rows)
    assert result['dq_evidence']['metrics']['failure_ratio'] == 0.30
    assert result['dq_evidence']['metrics']['failed_count'] == 3
    assert result['dq_evidence']['metrics']['ge_statistics']['unsuccessful_expectations'] == 0
    assert result['silver_snapshots'] == result['dq_evidence']['silver_snapshots']


def test_breaking_iceberg_nullable_change_preserves_prior_snapshot(silver):  # noqa: F811
    job.run_silver_transform_and_dq(MetadataConnection(), get_pipeline_settings(), bronze_override=[bronze()])
    table = silver.load_table('silver.destinations')
    snapshot = table.current_snapshot().snapshot_id
    with table.update_schema() as update:
        update.make_column_optional('canonical_name')
    with pytest.raises(BreakingSchemaError, match='became nullable'):
        job.run_silver_transform_and_dq(MetadataConnection(), get_pipeline_settings(), bronze_override=[bronze(name='Changed')])
    assert silver.load_table('silver.destinations').current_snapshot().snapshot_id == snapshot
    assert read_table_rows(silver, 'silver.destinations')[0]['canonical_name'] == 'Chùa Biển'


def test_exact_source_snapshot_excludes_later_bronze(silver, monkeypatch):  # noqa: F811
    from pipelines.tripmind_de.lakehouse import TABLE_DEFINITIONS, append_idempotent
    from types import SimpleNamespace
    monkeypatch.setattr(job, 'connect_spatial', lambda _: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(job, 'resolve_admin_geometry', lambda _, rows, lng, lat: rows[0])
    silver.create_namespace('bronze')
    from datetime import date, datetime
    from pipelines.tripmind_de.lakehouse import overwrite_table_rows
    for name, (schema, spec) in TABLE_DEFINITIONS.items():
        if name.startswith('bronze.'):
            silver.create_table(name, schema=schema, partition_spec=spec)
            overwrite_table_rows(silver, name, [])
    overwrite_table_rows(silver, 'bronze.raw_admin_units_vn', [dict(unit_code='48', name='Test',
        level_type='PROVINCE_CITY', sub_type='PROVINCE', parent_code=None, version='test',
        effective_from=date(2025,7,1), collected_at=datetime(2026,12,1), legacy_aliases=[], geometry_geojson='{"type":"Polygon","coordinates":[]}')])
    overwrite_table_rows(silver, 'quarantine.poi_quarantine', [])
    old = bronze()
    append_idempotent(silver, 'bronze.raw_poi_events', [old], ('ingestion_id',))
    a = silver.load_table('bronze.raw_poi_events').current_snapshot().snapshot_id
    append_idempotent(silver, 'bronze.raw_poi_events', [bronze(name='Later source',day=2)], ('ingestion_id',))
    result = job.run_silver_transform_and_dq(MetadataConnection(), get_pipeline_settings(), source_snapshots={'bronze.raw_poi_events':a, 'bronze.raw_admin_units_vn':silver.load_table('bronze.raw_admin_units_vn').current_snapshot().snapshot_id})
    assert result['source_snapshots']['bronze.raw_poi_events'] == a
    assert read_table_rows(silver, 'silver.destinations')[0]['canonical_name'] == 'Chùa Biển'
    pins = dict(result['source_snapshots'])
    pins['bronze.raw_poi_events'] = silver.load_table('bronze.raw_poi_events').current_snapshot().snapshot_id
    job.run_silver_transform_and_dq(MetadataConnection(), get_pipeline_settings(), source_snapshots=pins)
    assert read_table_rows(silver, 'silver.destinations')[0]['canonical_name'] == 'Later source'
    selection = dict(source_name=old['source_name'], province_code='48',
        start_date='2026-12-01T00:00:00+00:00', end_date='2026-12-02T00:00:00+00:00',
        source_snapshot_id=pins['bronze.raw_poi_events'], ingestion_ids=[old['ingestion_id']])
    historical = job.run_silver_transform_and_dq(MetadataConnection(), get_pipeline_settings(),
        source_snapshots=pins, source_filter=selection)
    assert historical['dq_evidence']['source_filter'] == selection
    assert historical['schema_evidence']['source_filter'] == selection
    assert read_table_rows(silver, 'silver.destinations')[0]['canonical_name'] == 'Chùa Biển'
    assert {row['alias_name'] for row in read_table_rows(silver, 'silver.destination_aliases')} == {'Chùa Biển'}
    with pytest.raises(ValueError, match='ingestion IDs'):
        job.run_silver_transform_and_dq(MetadataConnection(), get_pipeline_settings(),
            source_snapshots=pins, source_filter={**selection, 'ingestion_ids': []})
    for invalid in ({}, {'bronze.raw_poi_events':'latest'}, {'bronze.raw_poi_events':-1}):
        with pytest.raises(ValueError, match='snapshot IDs'):
            job.run_silver_transform_and_dq(MetadataConnection(), get_pipeline_settings(), source_snapshots=invalid)


def test_returned_snapshot_belongs_to_own_write_if_another_run_commits(silver, monkeypatch):  # noqa: F811
    import pyarrow as pa
    from pyiceberg.table import Table
    original = Table.overwrite
    injected = False

    def overwrite_then_race(table, frame, *args, **kwargs):
        nonlocal injected
        result = original(table, frame, *args, **kwargs)
        if table.name()[-1] == 'destinations' and not injected:
            injected = True
            other = silver.load_table('silver.destinations')
            changed = frame.to_pylist()
            changed[0]['canonical_name'] = 'Concurrent B'
            original(other, pa.Table.from_pylist(changed, schema=other.schema().as_arrow()))
        return result

    monkeypatch.setattr(Table, 'overwrite', overwrite_then_race)
    result = job.run_silver_transform_and_dq(MetadataConnection(), get_pipeline_settings(), bronze_override=[bronze()])
    own = result['silver_snapshots']['silver.destinations']
    latest = silver.load_table('silver.destinations').current_snapshot().snapshot_id
    assert own != latest
    assert read_table_rows(silver, 'silver.destinations', snapshot_id=own)[0]['canonical_name'] == 'Chùa Biển'
    assert read_table_rows(silver, 'silver.destinations')[0]['canonical_name'] == 'Concurrent B'
