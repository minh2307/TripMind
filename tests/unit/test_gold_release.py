"""Release gates use immutable Iceberg snapshots, including real historical contents."""
from datetime import date, datetime

import pytest
from pyiceberg.catalog.sql import SqlCatalog

from pipelines.tripmind_de import gold_release
from pipelines.tripmind_de.lakehouse import TABLE_DEFINITIONS, overwrite_table_rows


@pytest.fixture
def catalog(tmp_path):
    cat = SqlCatalog('release', uri=f'sqlite:///{tmp_path}/catalog.db', warehouse=f'file://{tmp_path}/warehouse')
    for namespace in ('bronze', 'silver', 'gold', 'quarantine'):
        cat.create_namespace(namespace)
    for name, (schema, spec) in TABLE_DEFINITIONS.items():
        cat.create_table(name, schema=schema, partition_spec=spec)
        if name != 'gold.release_manifests':
            overwrite_table_rows(cat, name, [])
    return cat


def evidence():
    metrics = {
        'dq': {'evaluated_count':1, 'failed_count':0, 'failure_ratio':0., 'threshold':.3,
               'ge_statistics':{'evaluated_expectations':8,'unsuccessful_expectations':0}},
        'schema': {'schema_compatible':True},
        'dbt': {'models':10,'checks':50},
        'volume': {'incoming':0,'anomalies':0,'drop_threshold':.2},
    }
    return {key: {'status':'PASS','run_id':'run-a','artifact':f'{key}.json','metrics':values}
            for key,values in metrics.items()}


def make_release(cat, **changes):
    args = dict(run_id='run-a', processing_date=date(2026, 12, 11),
                source_snapshots=gold_release.pin_snapshots(cat, gold_release.SOURCE_TABLES),
                silver_snapshots=gold_release.pin_snapshots(cat, gold_release.SILVER_TABLES),
                gold_snapshots=gold_release.pin_snapshots(cat, gold_release.GOLD_TABLES), evidence=evidence())
    for gate in ('dq','schema','dbt','volume'):
        args['evidence'][gate]['silver_snapshots'] = args['silver_snapshots']
        if gate != 'volume':
            args['evidence'][gate]['source_snapshots'] = args['source_snapshots']
    args['evidence']['dbt']['gold_snapshots'] = args['gold_snapshots']
    args.update(changes)
    return gold_release.build_release(cat, **args)


def test_gate_rejects_incomplete_evidence_and_latest(catalog):
    for gate in ('dq', 'schema', 'dbt', 'volume'):
        gates = evidence()
        gates.pop(gate)
        with pytest.raises(gold_release.ReleaseValidationError):
            make_release(catalog, evidence=gates)
    with pytest.raises(gold_release.ReleaseValidationError):
        make_release(catalog, silver_snapshots={'silver.destinations': 'latest'})
    with pytest.raises(gold_release.ReleaseValidationError):
        make_release(catalog, gold_snapshots={})
    gates = evidence()
    gates['dq']['status'] = 'FAIL'
    with pytest.raises(gold_release.ReleaseValidationError):
        make_release(catalog, evidence=gates)


def test_release_a_never_reads_b_and_manifest_is_immutable(catalog):
    row = dict(destination_sk='a', destination_id='a', canonical_name='Old name', category='FOOD',
               province_code='01', data_quality_score=80, verification_status='VERIFIED',
               is_stale=False, updated_at=datetime(2026, 12, 11))
    overwrite_table_rows(catalog, 'gold.dim_destination', [row])
    release = make_release(catalog)
    row['canonical_name'] = 'New name'
    overwrite_table_rows(catalog, 'gold.dim_destination', [row])
    loaded = gold_release.load_release(catalog, release['release_id'])
    assert gold_release.read_release_table(catalog, loaded, 'gold.dim_destination')[0]['canonical_name'] == 'Old name'
    assert gold_release.build_release(catalog, **{key: release[key] for key in
        ('run_id', 'processing_date', 'source_snapshots', 'silver_snapshots', 'gold_snapshots', 'evidence')})['release_id'] == release['release_id']
    assert len(gold_release.list_releases(catalog)) == 1
    with pytest.raises(gold_release.ReleaseValidationError):
        gold_release.load_release(catalog, 'latest')


def test_snapshot_query_resolves_timestamp_to_exact_old_values(catalog):
    row = {'date_key': 20261210, 'full_date': date(2026,12,10), 'year':2026, 'quarter':4, 'month':12, 'day_of_week':4}
    overwrite_table_rows(catalog, 'gold.dim_date', [row])
    old = catalog.load_table('gold.dim_date').current_snapshot()
    row['year'] = 2030
    overwrite_table_rows(catalog, 'gold.dim_date', [row])
    assert gold_release.query_snapshot(catalog, 'gold.dim_date', snapshot_id=old.snapshot_id)[0]['year'] == 2026
    assert gold_release.query_snapshot(catalog, 'gold.dim_date', timestamp=old.timestamp_ms)[0]['year'] == 2026


def test_gold_history_keeps_prior_dates_and_dimensions():
    old = [{'date_key': 20261210, 'destination_sk': 'old', 'dq_score': 80}]
    new = [{'date_key': 20261211, 'destination_sk': 'new', 'dq_score': 90}]
    assert gold_release.merge_history('gold.fct_poi_snapshot_daily', old, new) == old + new
    replacement = [{'date_key': 20261210, 'destination_sk': 'old', 'dq_score': 99}]
    assert gold_release.merge_history('gold.fct_poi_snapshot_daily', old, replacement) == replacement
    assert gold_release.merge_history('gold.dim_destination', [{'destination_sk': 'old'}], [{'destination_sk': 'new'}]) == [{'destination_sk': 'old'}, {'destination_sk': 'new'}]


def test_gate_rejects_evidence_for_different_snapshots(catalog):
    silver = gold_release.pin_snapshots(catalog, gold_release.SILVER_TABLES)
    source = gold_release.pin_snapshots(catalog, ['bronze.raw_poi_events'])
    gates = evidence()
    for key in ('dq','schema'):
        gates[key].update(source_snapshots=source, silver_snapshots={**silver, 'silver.destinations': 123456})
    with pytest.raises(gold_release.ReleaseValidationError):
        make_release(catalog, evidence=gates)


def test_lineage_rejects_unknown_sources_and_missing_bronze_mapping(catalog):
    from pipelines.tripmind_de.gold_serving_sync import validate_lineage
    row = dict(ingestion_id='ingestion-a',pipeline_run_id='run-a',source_name='OSM',source_record_id='node:1',
               province_code='48',raw_name='Known source',latitude=16.,longitude=108.,raw_payload_json='{}',
               source_updated_at=datetime(2026,12,10),collected_at=datetime(2026,12,10),payload_checksum='sum-a')
    overwrite_table_rows(catalog,'bronze.raw_poi_events',[row])
    release = make_release(catalog)
    destination = [{'destination_id':'a'}]
    mapping = dict(destination_id='a',source_name='OSM',source_record_id='node:1',ingestion_id='ingestion-a',payload_checksum='sum-a')
    with pytest.raises(gold_release.ReleaseValidationError,match='Every published'):
        validate_lineage(catalog,release,destination,[],{'OSM':'source-id'})
    with pytest.raises(gold_release.ReleaseValidationError,match='Unknown lineage source'):
        validate_lineage(catalog,release,destination,[mapping],{})
    with pytest.raises(gold_release.ReleaseValidationError,match='inconsistent Bronze'):
        validate_lineage(catalog,release,destination,[{**mapping,'payload_checksum':'wrong'}],{'OSM':'source-id'})
    [resolved] = validate_lineage(catalog,release,destination,[mapping],{'OSM':'source-id'})
    assert resolved['bronze_object_uri'] == f"iceberg://bronze.raw_poi_events/snapshots/{release['source_snapshots']['bronze.raw_poi_events']}/rows/ingestion-a"


def test_lakehouse_upgrade_adds_nullable_fields_and_commits_empty_snapshots(tmp_path,monkeypatch):
    from pyiceberg.schema import Schema
    from pipelines.tripmind_de import lakehouse
    from pipelines.tripmind_de.settings import get_pipeline_settings
    cat = SqlCatalog('upgrade',uri=f'sqlite:///{tmp_path}/upgrade.db',warehouse=f'file://{tmp_path}/warehouse')
    cat.create_namespace('silver')
    schema,spec = TABLE_DEFINITIONS['silver.destination_source_mappings']
    cat.create_table('silver.destination_source_mappings',schema=Schema(*schema.fields[:8]),partition_spec=spec)
    monkeypatch.setattr(lakehouse,'get_iceberg_catalog',lambda _:cat)
    monkeypatch.setattr(lakehouse,'ensure_minio_bucket',lambda _:None)
    lakehouse.ensure_lakehouse_tables(get_pipeline_settings())
    table = cat.load_table('silver.destination_source_mappings')
    assert not table.schema().find_field('ingestion_id').required
    assert not table.schema().find_field('payload_checksum').required
    assert all(cat.load_table(name).current_snapshot() is not None for name in TABLE_DEFINITIONS)
    assert all(lakehouse.read_table_rows(cat,name)==[] for name in TABLE_DEFINITIONS)


def test_empty_recomputed_daily_partition_replaces_previous_rows():
    old = [{'date_key':20261210,'destination_sk':'old'}]
    assert gold_release.merge_history('gold.fct_poi_snapshot_daily',old,[],processing_date=date(2026,12,10)) == []


def test_literal_pass_without_actual_check_results_is_rejected(catalog):
    release = make_release(catalog)
    gates = release['evidence']
    gates['dq']['metrics'] = {'checked':1}
    with pytest.raises(gold_release.ReleaseValidationError,match='DQ execution'):
        make_release(catalog,evidence=gates)
