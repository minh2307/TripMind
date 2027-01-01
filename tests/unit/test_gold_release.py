"""Release gates use immutable Iceberg snapshots, including real historical contents."""
from datetime import date, datetime
import csv
import io
from types import SimpleNamespace

import pyarrow.parquet as parquet
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pyiceberg.catalog.sql import SqlCatalog

from app.core.errors import register_exception_handlers
from app.core.security import AuthContext, get_current_user
from app.db.iceberg_reader import IcebergReader
from app.modules.analytics import router as analytics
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


def test_admin_gold_coverage_and_exports_read_the_same_pinned_release(catalog):
    day = 20261211
    coverage = [dict(date_key=day, province_unit_sk=f'p{i}', province_code=f'{i:02d}',
        province_name=f'Tỉnh {i}', total_pois=2 if i == 1 else 0, avg_dq_score=85.0 if i == 1 else 0.0,
        quarantine_count=0, pct_has_hours=50.0 if i == 1 else 0.0, pct_has_price=50.0 if i == 1 else 0.0,
        pct_stale=0.0) for i in range(1, 35)]
    overwrite_table_rows(catalog, 'gold.fct_provincial_coverage', coverage)
    overwrite_table_rows(catalog, 'gold.dim_administrative_unit', [dict(
        admin_unit_sk='p1', admin_unit_id='province', unit_code='01', name='Tỉnh 1', normalized_name='tinh 1',
        level_type='PROVINCE_CITY', sub_type='PROVINCE', version='v1', effective_from=date(2026, 1, 1), is_current=True)])
    overwrite_table_rows(catalog, 'gold.dim_data_source', [
        dict(source_sk=source, source_name=source, license_type='CC0', tos_approved=True, is_active=True)
        for source in ('WIKIDATA', 'INTERNAL')])
    overwrite_table_rows(catalog, 'gold.dim_destination', [dict(
        destination_sk=key, destination_id=key, canonical_name=f'Điểm {key}', category='CULTURE', province_code='01',
        primary_source=source, data_quality_score=score, verification_status='VERIFIED', is_stale=False,
        updated_at=datetime(2026, 12, 11))
        for key, source, score in [('a', 'WIKIDATA', 90), ('b', 'INTERNAL', 80)]])
    overwrite_table_rows(catalog, 'gold.fct_poi_snapshot_daily', [dict(
        date_key=day, destination_sk=key, admin_unit_sk='p1', source_sk=source, dq_score=score,
        has_opening_hours=available, has_ticket_price=available, is_stale=False)
        for key, source, score, available in [('a', 'WIKIDATA', 90, True), ('b', 'INTERNAL', 80, False)]])
    overwrite_table_rows(catalog, 'gold.fct_search_demand_daily', [dict(
        date_key=day, admin_unit_sk='p1', category='CULTURE', search_count=7, zero_result_count=2)])
    overwrite_table_rows(catalog, 'gold.fct_affiliate_attribution_daily', [dict(
        date_key=day, admin_unit_sk='p1', partner_sk='one', service_group='ACTIVITY',
        attribution_type='PLATFORM_DIRECT', click_count=3, unique_session_count=2,
        estimated_commission_vnd=10, guide_share_vnd=0, platform_share_vnd=10)])
    release = make_release(catalog)
    release_id = release['release_id']
    overwrite_table_rows(catalog, 'gold.fct_provincial_coverage', [])

    source_rows = [
        dict(source_name='WIKIDATA', redistribution_policy='PUBLIC_OK', tos_approved=True, is_active=True),
        dict(source_name='INTERNAL', redistribution_policy='INTERNAL_ONLY', tos_approved=True, is_active=True),
    ]
    reader = IcebergReader('', '', '', '')
    reader._catalog = catalog
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(analytics.router)
    app.state.iceberg = reader
    app.state.db = SimpleNamespace(fetch_one=lambda *_: {'release_id': release_id}, fetch_all=lambda *_: source_rows)
    app.dependency_overrides[get_current_user] = lambda: AuthContext('USER', 'admin', 'DATA_ADMIN')
    client = TestClient(app)
    response = client.get('/api/v1/analytics/coverage/gold')
    assert response.status_code == 200
    report = response.json()
    assert report['release_id'] == release_id
    assert len(report['provinces']) == 34
    assert report['provinces'][0]['total_pois'] == 2
    assert report['provinces'][0]['missing_hours'] == report['provinces'][0]['missing_price'] == 1
    assert report['provinces'][-1]['total_pois'] == 0
    assert report['search_count'] == 7
    assert report['search_demand_daily'] == [{'date_key': day, 'search_count': 7, 'zero_result_count': 2}]
    assert report['affiliate_clicks'] == {'HOTEL': 0, 'FOOD': 0, 'ACTIVITY': 3, 'TRANSPORT': 0}

    filtered = client.get('/api/v1/analytics/coverage/gold', params={
        'province_code': '01', 'source_name': 'WIKIDATA', 'date_from': '2026-12-11', 'date_to': '2026-12-11',
    }).json()
    assert len(filtered['provinces']) == 1 and filtered['provinces'][0]['total_pois'] == 1
    assert [row['destination_id'] for row in filtered['destinations']['items']] == ['a']
    csv_result = client.get('/api/v1/analytics/coverage/export', params={'format': 'csv', 'release_id': release_id})
    pq_result = client.get('/api/v1/analytics/coverage/export', params={'format': 'parquet', 'release_id': release_id})
    assert csv_result.status_code == pq_result.status_code == 200
    csv_rows = list(csv.DictReader(io.StringIO(csv_result.content.decode('utf-8-sig'))))
    pq_rows = parquet.ParquetFile(io.BytesIO(pq_result.content)).read().to_pylist()
    assert len(csv_rows) == len(pq_rows) == 34
    assert int(csv_rows[0]['total_pois']) == pq_rows[0]['total_pois'] == 1
    assert csv_rows[0]['release_id'] == pq_rows[0]['release_id'] == release_id
    assert 'WIKIDATA' in csv_rows[0]['source_provenance'] and 'INTERNAL' not in csv_rows[0]['source_provenance']
    app.dependency_overrides[get_current_user] = lambda: AuthContext('USER', 'traveler', 'TRAVELER')
    assert client.get('/api/v1/analytics/coverage/export').status_code == 403


def test_quarantine_queue_filters_feedback_and_paginates_persisted_statuses():
    items = [
        {'quarantine_id': 'a', 'source_name': 'USER_FEEDBACK', 'failed_at': '2026-12-10T10:00:00'},
        {'quarantine_id': 'b', 'source_name': 'USER_FEEDBACK', 'failed_at': '2026-12-11T10:00:00'},
        {'quarantine_id': 'c', 'source_name': 'WIKIDATA', 'failed_at': '2026-12-11T11:00:00'},
        {'quarantine_id': 'd', 'source_name': 'USER_FEEDBACK', 'failed_at': '2026-12-11T12:00:00'},
    ]
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(analytics.router)
    app.state.iceberg = SimpleNamespace(list_quarantine_records=lambda limit: items)
    app.state.db = SimpleNamespace(fetch_all=lambda *_: [{'quarantine_id': 'b', 'resolution': 'REPLAYED'}])
    app.dependency_overrides[get_current_user] = lambda: AuthContext('USER', 'admin', 'DATA_ADMIN')
    client = TestClient(app)
    response = client.get('/api/v1/quarantine', params={
        'source_name': 'USER_FEEDBACK', 'date_from': '2026-12-11', 'limit': 1, 'offset': 1, 'review_status': 'ALL',
    })
    assert response.json() == {
        'items': [{**items[1], 'resolution_status': 'REPLAYED'}], 'total': 2, 'offset': 1, 'limit': 1,
    }
    assert client.get('/api/v1/quarantine').json()['total'] == 3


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


def test_custom_s3_endpoint_disables_ec2_metadata_by_default(monkeypatch):
    import os
    from app.db import iceberg_reader
    from pipelines.tripmind_de import lakehouse
    from pipelines.tripmind_de.settings import get_pipeline_settings

    monkeypatch.setattr(lakehouse, 'RestCatalog', lambda **kwargs: object())
    monkeypatch.setattr(iceberg_reader, 'RestCatalog', lambda **kwargs: object())

    monkeypatch.delenv('AWS_EC2_METADATA_DISABLED', raising=False)
    lakehouse.get_iceberg_catalog(get_pipeline_settings())
    assert os.environ.get('AWS_EC2_METADATA_DISABLED') == 'true'

    monkeypatch.delenv('AWS_EC2_METADATA_DISABLED', raising=False)
    reader = iceberg_reader.IcebergReader('http://127.0.0.1:8181', 'http://127.0.0.1:9000', 'u', 'p')
    reader._get_catalog()
    assert os.environ.get('AWS_EC2_METADATA_DISABLED') == 'true'

    monkeypatch.setenv('AWS_EC2_METADATA_DISABLED', 'false')
    lakehouse.get_iceberg_catalog(get_pipeline_settings())
    assert os.environ.get('AWS_EC2_METADATA_DISABLED') == 'false'
