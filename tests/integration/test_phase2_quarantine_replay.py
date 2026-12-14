"""Real PostgreSQL + local Iceberg queue/replay fault proof, opt-in scratch schema."""
import os
import sys
import uuid
from pathlib import Path

import psycopg
import pyarrow as pa
import pytest
from fastapi.testclient import TestClient
from pyiceberg.catalog.sql import SqlCatalog

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'services/api'))
sys.path.insert(0, str(ROOT / 'tests/unit'))

from app.main import create_app
from app.db.iceberg_reader import IcebergReader
from app.db.postgres import PostgresStore
from auth_helpers import FakeSecurityRedis, issue_test_token
from migrations.baseline import baseline_sql
from pipelines.tripmind_de import silver_transform_dq as job
from pipelines.tripmind_de.lakehouse import TABLE_DEFINITIONS, append_idempotent, read_table_rows
from pipelines.tripmind_de.settings import get_pipeline_settings
from test_silver_current_state import bronze

pytestmark = pytest.mark.skipif(not os.getenv('PHASE2_DQ_DSN'), reason='requires explicitly prepared disposable PostgreSQL')


@pytest.fixture
def environment(tmp_path, monkeypatch):
    dsn = os.environ['PHASE2_DQ_DSN']
    schema = f'phase2_dq_{uuid.uuid4().hex}'
    with psycopg.connect(dsn, autocommit=True) as admin:
        for extension in ('postgis', 'pg_trgm', 'pgcrypto', 'vector'):
            admin.execute(f'CREATE EXTENSION IF NOT EXISTS {extension} WITH SCHEMA public')
        admin.execute(f'CREATE SCHEMA {schema}')
    scoped = psycopg.conninfo.make_conninfo(dsn, options=f'-csearch_path={schema},public')
    with psycopg.connect(scoped) as conn:
        for sql in baseline_sql():
            conn.execute(sql)
        conn.execute((ROOT / 'sql/postgis/08_quarantine_review.sql').read_text())
        conn.execute((ROOT / 'sql/postgis/09_gold_release.sql').read_text())
        conn.execute("""INSERT INTO data_sources(source_name,license_type,tos_approved,is_active)
            VALUES ('OSM_OVERPASS_GEOFABRIK','ODBL',TRUE,TRUE) ON CONFLICT DO NOTHING""")
        conn.execute("""INSERT INTO administrative_units(id,unit_code,name,normalized_name,level_type,sub_type,version,effective_from,is_current,boundary_geom)
            VALUES (%s::uuid, '48', 'Test province', 'test province', 'PROVINCE_CITY', 'PROVINCE', 'fixture', CURRENT_DATE,TRUE,
            ST_Multi(ST_GeomFromText('POLYGON((108 16,109 16,109 17,108 17,108 16))',4326))::geography)""",
            ('0151c554-fa66-4e53-88b2-8635c34acd9a',))
    cat = SqlCatalog('dq_test', uri=f'sqlite:///{tmp_path}/catalog.db', warehouse=f'file://{tmp_path}/warehouse')
    for ns in ('bronze', 'silver', 'quarantine', 'gold'):
        cat.create_namespace(ns)
    for name, (schema_def, spec) in TABLE_DEFINITIONS.items():
        table = cat.create_table(name, schema=schema_def, partition_spec=spec)
        table.overwrite(pa.Table.from_pylist([], schema=table.schema().as_arrow()))
    from datetime import date, datetime
    import json
    from pipelines.tripmind_de.lakehouse import overwrite_table_rows
    overwrite_table_rows(cat, 'bronze.raw_admin_units_vn', [dict(unit_code='48', name='Test province',
        level_type='PROVINCE_CITY', sub_type='PROVINCE', parent_code=None, version='fixture',
        effective_from=date.today(), collected_at=datetime.now(), legacy_aliases=[],
        geometry_geojson=json.dumps({'type':'MultiPolygon','coordinates':[[[[108,16],[109,16],[109,17],[108,17],[108,16]]]]}))])
    monkeypatch.setattr(job, 'get_iceberg_catalog', lambda _: cat)
    from pipelines.tripmind_de import gold_dbt_runner
    monkeypatch.setattr(gold_dbt_runner, 'get_iceberg_catalog', lambda _: cat)
    reader = IcebergReader('unused', 'unused', 'unused', 'unused')
    reader._catalog = cat
    app = create_app()
    app.state.db = PostgresStore(scoped)
    app.state.redis = FakeSecurityRedis()
    app.state.iceberg = reader
    app.state.db.open()
    client = TestClient(app)
    yield cat, scoped, client, app
    app.state.db.close()
    # Scratch schema is retained for inspection; no destructive cleanup.


def test_real_api_quarantine_review_replay_and_retry(environment):
    cat, scoped, client, app = environment
    admin = issue_test_token(app, str(uuid.uuid4()), 'DATA_ADMIN')
    user = issue_test_token(app, str(uuid.uuid4()), 'TRAVELER')
    headers = {'Authorization': f'Bearer {admin}'}
    bad = bronze(lat=0)
    append_idempotent(cat, 'bronze.raw_poi_events', [bad], ('ingestion_id',))
    with psycopg.connect(scoped) as conn:
        with pytest.raises(ValueError, match='failure ratio'):
            job.run_silver_transform_and_dq(conn, get_pipeline_settings())
    [quarantine] = read_table_rows(cat, 'quarantine.poi_quarantine')
    qid = quarantine['quarantine_id']
    url = f'/api/v1/quarantine/{qid}/resolve'
    assert client.post(url, headers={'Authorization': f'Bearer {user}'}, json={'resolution': 'DISCARDED'}).status_code == 403
    assert client.post(f'/api/v1/quarantine/{uuid.uuid4()}/resolve', headers=headers, json={'resolution': 'DISCARDED'}).status_code == 404
    assert client.post(url, headers=headers, json={'resolution': 'APPROVED_REPLAY'}).status_code == 400
    assert client.post(url, headers=headers, json={'resolution':'APPROVED_REPLAY', 'corrected_payload':{'latitude':'wrong-type'}}).status_code == 400
    payload = {'resolution': 'APPROVED_REPLAY', 'corrected_payload': {'latitude': 16.06}, 'note': 'Reviewed fixture point'}
    for _ in range(2):
        response = client.post(url, headers=headers, json=payload)
        assert response.status_code == 200, response.text
        assert response.json()['status'] == 'APPROVED_REPLAY'
    with psycopg.connect(scoped) as conn:
        result = job.run_silver_transform_and_dq(conn, get_pipeline_settings())
        assert result['dq_evidence']['status'] == 'PASS'
        assert conn.execute("SELECT resolution FROM quarantine_reviews").fetchone() == ('REPLAYED',)
        job.run_silver_transform_and_dq(conn, get_pipeline_settings())
        assert conn.execute("SELECT count(*) FROM audit_logs WHERE action='QUARANTINE_APPROVED_REPLAY'").fetchone()[0] == 1
        assert conn.execute("SELECT count(*) FROM audit_logs WHERE action='QUARANTINE_REPLAYED'").fetchone()[0] == 1
    rows = read_table_rows(cat, 'bronze.raw_poi_events')
    assert len(rows) == 2
    [destination] = read_table_rows(cat, 'silver.destinations')
    assert destination['latitude'] == 16.06
    assert client.post(url, headers=headers, json=payload).json()['status'] == 'REPLAYED'
    assert client.post(url, headers=headers, json={'resolution': 'DISCARDED'}).status_code == 409
    assert client.get('/api/v1/quarantine', headers=headers).json()['items'] == []


def test_discarded_does_not_reappear_after_failed_run(environment):
    cat, scoped, client, app = environment
    headers = {'Authorization': 'Bearer ' + issue_test_token(app, str(uuid.uuid4()), 'DATA_ADMIN')}
    bad = bronze(lat=0)
    append_idempotent(cat, 'bronze.raw_poi_events', [bad], ('ingestion_id',))
    for attempt in range(2):
        with psycopg.connect(scoped) as conn:
            with pytest.raises(ValueError):
                job.run_silver_transform_and_dq(conn, get_pipeline_settings())
        [record] = read_table_rows(cat, 'quarantine.poi_quarantine')
        if attempt == 0:
            url = f"/api/v1/quarantine/{record['quarantine_id']}/resolve"
            assert client.post(url, headers=headers, json={'resolution':'DISCARDED'}).json()['status'] == 'DISCARDED'
    assert client.get('/api/v1/quarantine', headers=headers).json()['items'] == []
    assert len(read_table_rows(cat, 'bronze.raw_poi_events')) == 1


def test_feedback_review_uses_same_real_replay_queue(environment):
    from datetime import datetime
    cat, scoped, client, app = environment
    headers = {'Authorization': 'Bearer ' + issue_test_token(app, str(uuid.uuid4()), 'DATA_ADMIN')}
    append_idempotent(cat, 'bronze.raw_poi_events', [bronze()], ('ingestion_id',))
    with psycopg.connect(scoped) as conn:
        job.run_silver_transform_and_dq(conn, get_pipeline_settings())
    [destination] = read_table_rows(cat, 'silver.destinations')
    event_id = str(uuid.uuid4())
    append_idempotent(cat, 'bronze.stream_poi_feedback', [{
        'event_id': event_id, 'event_time': datetime(2026, 12, 12), 'schema_version':'1.0.0',
        'destination_id': destination['destination_id'], 'issue_type':'WRONG_HOURS',
        'suggested_fields':'{"opening_hours":"24/7"}', 'note_redacted':None,
        'ingested_at':datetime(2026,12,12)}], ('event_id',))
    queue = client.get('/api/v1/quarantine', headers=headers).json()['items']
    assert queue[0]['quarantine_id'] == event_id
    payload = {'resolution':'APPROVED_REPLAY','corrected_payload':{'raw_payload_json':'{"opening_hours_raw":"24/7"}'}}
    response = client.post(f'/api/v1/quarantine/{event_id}/resolve', headers=headers, json=payload)
    assert response.status_code == 200, response.text
    with psycopg.connect(scoped) as conn:
        job.run_silver_transform_and_dq(conn, get_pipeline_settings())
        silver_result = job.run_silver_transform_and_dq(conn, get_pipeline_settings())
        from pipelines.tripmind_de.gold_dbt_runner import run_dbt_gold_marts
        from pipelines.tripmind_de.gold_release import read_release_table
        release = run_dbt_gold_marts(conn, get_pipeline_settings(), dbt_bin=str(ROOT / '.venv/bin/dbt'),
            source_snapshots=silver_result['source_snapshots'], silver_snapshots=silver_result['silver_snapshots'],
            dq_evidence=silver_result['dq_evidence'], schema_evidence=silver_result['schema_evidence'])
        [gold] = read_release_table(cat, release, 'gold.dim_destination')
        assert gold['opening_hours_json'] is not None
    [corrected] = read_table_rows(cat, 'silver.destinations')
    assert corrected['opening_hours_json'] is not None
    assert len(read_table_rows(cat, 'bronze.raw_poi_events')) == 2
    assert client.get('/api/v1/quarantine', headers=headers).json()['items'] == []


def test_approved_bad_correction_stays_pending_after_dq_failure_without_duplicates(environment):
    cat, scoped, client, app = environment
    headers = {'Authorization': 'Bearer ' + issue_test_token(app, str(uuid.uuid4()), 'DATA_ADMIN')}
    append_idempotent(cat, 'bronze.raw_poi_events', [bronze(lat=0)], ('ingestion_id',))
    with psycopg.connect(scoped) as conn:
        with pytest.raises(ValueError):
            job.run_silver_transform_and_dq(conn, get_pipeline_settings())
    [record] = read_table_rows(cat, 'quarantine.poi_quarantine')
    # Approval is a steward decision, never an override of the quality gate.
    response = client.post(f"/api/v1/quarantine/{record['quarantine_id']}/resolve", headers=headers,
        json={'resolution':'APPROVED_REPLAY','corrected_payload':{'latitude':1}})
    assert response.status_code == 200
    for _ in range(2):
        with psycopg.connect(scoped) as conn:
            with pytest.raises(ValueError):
                job.run_silver_transform_and_dq(conn, get_pipeline_settings())
            assert conn.execute("SELECT resolution FROM quarantine_reviews").fetchone()[0] == 'APPROVED_REPLAY'
            assert conn.execute("SELECT count(*) FROM data_quality_runs WHERE passed IS FALSE").fetchone()[0] >= 1
    assert len(read_table_rows(cat, 'bronze.raw_poi_events')) == 2
    assert read_table_rows(cat, 'silver.destinations') == []
    assert read_table_rows(cat, 'gold.dim_destination') == []
