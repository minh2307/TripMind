"""Real local Iceberg/dbt/PostGIS release, time travel, atomicity and recovery proof."""
from __future__ import annotations

import json
import os
import subprocess
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import psycopg
import pytest
from pyiceberg.catalog.sql import SqlCatalog

from pipelines.tripmind_de import gold_dbt_runner as runner, gold_serving_sync as serving, silver_transform_dq as silver
from pipelines.tripmind_de.gold_release import read_release_table
from pipelines.tripmind_de.lakehouse import TABLE_DEFINITIONS, overwrite_table_rows, read_table_rows
from pipelines.tripmind_de.settings import get_pipeline_settings

pytestmark = pytest.mark.skipif(not os.getenv('GOLD_PHASE2_DATABASE_URL'), reason='Dedicated disposable PostGIS URL required')
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def setup(tmp_path, monkeypatch):
    url = os.environ['GOLD_PHASE2_DATABASE_URL']
    conn = psycopg.connect(url)
    schema = 'gold_test_' + uuid.uuid4().hex
    with conn.cursor() as cur:
        cur.execute(f'CREATE SCHEMA {schema}')
        cur.execute(f'SET search_path TO {schema},public')
        cur.execute((ROOT/'sql/postgis/03_operational_postgis_schema.sql').read_text())
        cur.execute((ROOT/'sql/postgis/08_quarantine_review.sql').read_text())
        cur.execute((ROOT/'sql/postgis/09_gold_release.sql').read_text())
        cur.execute((ROOT/'sql/postgis/11_redistribution_policy.sql').read_text())
        cur.execute((ROOT/'sql/postgis/12_rag_embedding_contract.sql').read_text())
        cur.execute("INSERT INTO data_sources(source_name,license_type,tos_approved,is_active) VALUES('OSM_OVERPASS_GEOFABRIK','ODbL',TRUE,TRUE)")
        cur.execute("""INSERT INTO administrative_units(id,unit_code,name,normalized_name,level_type,sub_type,version,effective_from,boundary_geom)
                       VALUES('0151c554-fa66-4e53-88b2-8635c34acd9a','48','Da Nang','da nang','PROVINCE_CITY','MUNICIPALITY','test','2025-07-01',ST_GeogFromText('MULTIPOLYGON(((108 15.9,108.5 15.9,108.5 16.5,108 16.5,108 15.9)))'))""")
    conn.commit()
    cat = SqlCatalog('release', uri=f'sqlite:///{tmp_path}/catalog.db', warehouse=f'file://{tmp_path}/warehouse')
    for ns in ('bronze','silver','gold','quarantine'):
        cat.create_namespace(ns)
    for table,(schema_def,spec) in TABLE_DEFINITIONS.items():
        cat.create_table(table,schema=schema_def,partition_spec=spec)
        overwrite_table_rows(cat,table,[])
    from datetime import date
    overwrite_table_rows(cat, 'bronze.raw_admin_units_vn', [dict(unit_code='48', name='Da Nang',
        level_type='PROVINCE_CITY', sub_type='MUNICIPALITY', parent_code=None, version='test',
        effective_from=date(2025,7,1), collected_at=datetime(2026,12,1), legacy_aliases=[],
        geometry_geojson=json.dumps({'type':'MultiPolygon','coordinates':[[[[108,15.9],[108.5,15.9],[108.5,16.5],[108,16.5],[108,15.9]]]]}))])
    for module in (runner,serving,silver):
        monkeypatch.setattr(module,'get_iceberg_catalog',lambda _:cat)
    class Cache:
        patterns = []
        def scan_iter(self,**kwargs):
            self.patterns.append(kwargs['match'])
            return iter([kwargs['match'].replace('*','test')])
        def delete(self,*keys): return len(keys)
        def close(self): pass
    monkeypatch.setattr(serving.redis.Redis,'from_url',lambda *a,**kw:Cache())
    settings = replace(get_pipeline_settings(),database_url=url)
    yield conn,cat,settings,tmp_path,Cache
    conn.close()  # Schemas are intentionally retained as disposable evidence; no destructive cleanup.


def bronze(count=10,day=10,name='Known old'):
    return [dict(ingestion_id=str(uuid.uuid5(uuid.NAMESPACE_URL,f'{day}:{i}')),pipeline_run_id=str(uuid.uuid4()),
                 source_name='OSM_OVERPASS_GEOFABRIK',source_record_id=f'node:{i}',province_code='48',
                 raw_name=f'{name} {i}',latitude=16.0+i*0.01,longitude=108.2,
                 raw_payload_json=json.dumps({'category':'CULTURE','description':f'Known description {day}',
                     'opening_hours_raw':'24/7','estimated_ticket_price_vnd':10000}),
                 source_updated_at=datetime(2026,12,day),collected_at=datetime(2026,12,day),payload_checksum=f'{day}:{i}')
            for i in range(count)]


def build(conn,cat,settings,rows,day):
    overwrite_table_rows(cat,'bronze.raw_poi_events',rows)
    dq = silver.run_silver_transform_and_dq(conn,settings)
    return runner.run_dbt_gold_marts(conn,settings,dbt_bin=str(ROOT/'.venv/bin/dbt'),
            processing_date=f'2026-12-{day}',source_snapshots=dq['source_snapshots'],
            silver_snapshots=dq['silver_snapshots'],dq_evidence=dq['dq_evidence'],schema_evidence=dq['schema_evidence'])


def scalar(conn,sql):
    with conn.cursor() as cur:
        cur.execute(sql)
        return cur.fetchone()[0]


def test_full_gold_release_history_atomic_restore_and_lineage(setup,monkeypatch):
    conn,cat,settings,tmp_path,Cache = setup
    overwrite_table_rows(cat,'bronze.stream_search_telemetry',[dict(event_id=str(uuid.uuid4()),event_time=datetime(2026,12,9),
        schema_version='1.0.0',query_normalized='museum',admin_unit_id=None,category=None,result_count=0,zero_result=True,ingested_at=datetime(2026,12,9))])
    a = build(conn,cat,settings,bronze(),10)
    assert len(a['gold_snapshots']) == 10
    assert read_release_table(cat,a,'gold.fct_search_demand_daily') == [dict(date_key=20261209,admin_unit_sk=None,category='ALL',search_count=1,zero_result_count=1)]
    serving.sync_gold_to_postgis(conn,settings,release_id=a['release_id'])
    assert scalar(conn,"SELECT canonical_name FROM destinations ORDER BY canonical_name LIMIT 1") == 'Known old 0'
    assert scalar(conn,'SELECT COUNT(*) FROM data_lineage_records') == 10
    serving.sync_gold_to_postgis(conn,settings,release_id=a['release_id'])
    assert scalar(conn,'SELECT COUNT(*) FROM data_lineage_records') == 10
    assert scalar(conn,'SELECT COUNT(*) FROM data_lineage_records WHERE bronze_ingestion_id IS NOT NULL AND bronze_snapshot_id IS NOT NULL') == 10
    b = build(conn,cat,settings,bronze(day=11,name='Known new'),11)
    assert {r['date_key'] for r in read_release_table(cat,b,'gold.fct_poi_snapshot_daily')} == {20261210,20261211}
    # B exists globally, but publishing A must still use only A's exact input snapshot.
    serving.sync_gold_to_postgis(conn,settings,release_id=a['release_id'])
    assert scalar(conn,"SELECT canonical_name FROM destinations ORDER BY canonical_name LIMIT 1") == 'Known old 0'
    serving.sync_gold_to_postgis(conn,settings,release_id=b['release_id'])
    assert scalar(conn,"SELECT canonical_name FROM destinations ORDER BY canonical_name LIMIT 1") == 'Known new 0'
    # Inject a DB failure after POI writes but before pointer publication.
    with conn.cursor() as cur:
        cur.execute("""CREATE FUNCTION reject_publication() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
                       RAISE EXCEPTION 'injected failure'; END $$""")
        cur.execute("CREATE TRIGGER publication_fault BEFORE UPDATE ON gold_publication FOR EACH ROW EXECUTE FUNCTION reject_publication()")
    conn.commit()
    with pytest.raises(psycopg.Error):
        serving.sync_gold_to_postgis(conn,settings,release_id=a['release_id'])
    assert scalar(conn,"SELECT canonical_name FROM destinations ORDER BY canonical_name LIMIT 1") == 'Known new 0'
    assert serving.active_release_id(conn) == b['release_id']
    # Disable only this fixture's trigger so the recovery path can run.
    with conn.cursor() as cur:
        cur.execute('ALTER TABLE gold_publication DISABLE TRIGGER publication_fault')
    conn.commit()
    serving.restore_release(conn,settings,a['release_id'])
    assert scalar(conn,"SELECT canonical_name FROM destinations ORDER BY canonical_name LIMIT 1") == 'Known old 0'
    assert 'Known old 0' in {row['canonical_name'] for row in read_release_table(cat,a,'gold.dim_destination')}
    old_id = a['gold_snapshots']['gold.dim_destination']
    for selector in (['--snapshot-id',str(old_id)],['--timestamp',datetime.fromtimestamp(cat.load_table('gold.dim_destination').snapshot_by_id(old_id).timestamp_ms/1000,timezone.utc).isoformat()]):
        output=subprocess.check_output([str(ROOT/'.venv/bin/python'),'scripts/gold_release.py','--catalog-uri',f'sqlite:///{tmp_path}/catalog.db',
                '--warehouse',f'file://{tmp_path}/warehouse','query','--table','gold.dim_destination',*selector],cwd=ROOT,text=True)
        assert 'Known old 0' in {row['canonical_name'] for row in json.loads(output)['rows']}
    assert serving.refresh_destination_freshness(conn,settings,now=datetime(2027,2,1,tzinfo=timezone.utc))['stale_updated'] == 10
    assert scalar(conn,"SELECT COUNT(*) FROM destinations WHERE is_stale AND verification_status='STALE'") == 10
    def rag_outage(_conn):
        raise ConnectionError('injected RAG outage')
    monkeypatch.setattr(serving,'sync_rag_embeddings',rag_outage)
    with pytest.raises(RuntimeError,match='RAG synchronization requires retry'):
        serving.sync_gold_to_postgis(conn,settings,release_id=a['release_id'])
    assert serving.active_release_id(conn) == a['release_id']
    assert scalar(conn,"SELECT COUNT(*) FROM system_alerts WHERE alert_code='GOLD_RAG_SYNC_FAILED'") == 1
    assert scalar(conn,"SELECT COUNT(*) FROM pipeline_runs WHERE status='PARTIAL'") >= 1
    monkeypatch.setattr(serving,'sync_rag_embeddings',lambda _conn:{'chunks_upserted':0})
    assert serving.sync_gold_to_postgis(conn,settings,release_id=a['release_id'])['status'] == 'SUCCESS'


def test_volume_boundary_tombstones_cache_retry_and_restore_cli(setup,monkeypatch):
    from urllib.parse import quote
    conn,cat,settings,tmp_path,Cache = setup
    a = build(conn,cat,settings,bronze(),10)
    serving.sync_gold_to_postgis(conn,settings,release_id=a['release_id'])
    with conn.cursor() as cur:
        cur.execute('CREATE TABLE preserved_trip_reference(destination_id UUID REFERENCES destinations(id))')
        cur.execute("INSERT INTO preserved_trip_reference SELECT id FROM destinations WHERE primary_source_record_id='node:9'")
    conn.commit()
    # 20% is the allowed boundary; removed rows remain valid historical references.
    b = build(conn,cat,settings,bronze(count=8,day=11,name='Boundary'),11)
    def unavailable(*args,**kwargs):
        raise ConnectionError('injected cache outage')
    monkeypatch.setattr(serving.redis.Redis,'from_url',unavailable)
    result = serving.sync_gold_to_postgis(conn,settings,release_id=b['release_id'])
    assert result['status'] == 'CACHE_RETRY_PENDING'
    assert scalar(conn,'SELECT COUNT(*) FROM destinations WHERE serving_active') == 8
    assert scalar(conn,'SELECT COUNT(*) FROM destinations WHERE NOT serving_active') == 2
    assert scalar(conn,'SELECT COUNT(*) FROM preserved_trip_reference') == 1
    assert scalar(conn,"SELECT COUNT(*) FROM gold_cache_invalidations WHERE status='PENDING' AND attempts=1") == 1
    assert scalar(conn,"SELECT COUNT(*) FROM system_alerts WHERE alert_code='GOLD_CACHE_INVALIDATION_FAILED'") >= 1
    monkeypatch.setattr(serving.redis.Redis,'from_url',lambda *args,**kwargs:Cache())
    assert serving.retry_cache_invalidations(conn,settings)['pending'] == 0
    assert {'gold:*','rag:*'}.issubset(Cache.patterns)
    assert scalar(conn,"SELECT COUNT(*) FROM gold_cache_invalidations WHERE status='PENDING'") == 0
    # Build using an explicitly loose fixture threshold, then enforce the production-config gate at publication.
    serving.sync_gold_to_postgis(conn,settings,release_id=a['release_id'])
    c = build(conn,cat,replace(settings,volume_anomaly_drop_threshold=1.),bronze(count=5,day=12,name='Half'),12)
    with pytest.raises(serving.VolumeAnomalyError):
        serving.sync_gold_to_postgis(conn,settings,release_id=c['release_id'])
    assert scalar(conn,'SELECT COUNT(*) FROM destinations WHERE serving_active') == 10
    assert serving.active_release_id(conn) == a['release_id']
    assert scalar(conn,"SELECT COUNT(*) FROM system_alerts WHERE alert_code='VOLUME_ANOMALY'") == 1
    serving.sync_gold_to_postgis(conn,settings,release_id=b['release_id'])
    schema = scalar(conn,'SELECT current_schema()')
    conn.commit()
    env = os.environ.copy()
    env['DATABASE_URL'] = settings.database_url + '?options=' + quote(f'-csearch_path={schema},public')
    # A real second process reads the durable manifest/catalog and restores old serving values.
    output = subprocess.check_output([str(ROOT/'.venv/bin/python'),'scripts/gold_release.py','--catalog-uri',f'sqlite:///{tmp_path}/catalog.db',
            '--warehouse',f'file://{tmp_path}/warehouse','restore','--release-id',a['release_id']],cwd=ROOT,env=env,text=True)
    assert json.loads(output)['release_id'] == a['release_id']
    assert scalar(conn,'SELECT COUNT(*) FROM destinations WHERE serving_active') == 10
    assert scalar(conn,"SELECT canonical_name FROM destinations ORDER BY canonical_name LIMIT 1") == 'Known old 0'
    assert 'Known old 0' in {row['canonical_name'] for row in read_release_table(cat,a,'gold.dim_destination')}



def test_historical_admin_snapshot_controls_silver_and_gold(setup):
    from datetime import date
    from pipelines.tripmind_de.gold_release import SOURCE_TABLES, pin_snapshots
    conn, cat, settings, tmp_path, _ = setup
    old_id = '0151c554-fa66-4e53-88b2-8635c34acd9a'
    old_admin = dict(unit_code='48', name='Pinned Da Nang', level_type='PROVINCE_CITY',
        sub_type='MUNICIPALITY', parent_code=None, version='test', effective_from=date(2025,7,1),
        geometry_geojson=json.dumps({'type':'MultiPolygon','coordinates':[[[[108,15.9],[108.5,15.9],[108.5,16.5],[108,16.5],[108,15.9]]]]}),
        legacy_aliases=['Pinned legacy'], collected_at=datetime(2026,12,1))
    overwrite_table_rows(cat, 'bronze.raw_admin_units_vn', [old_admin])
    old_poi = bronze(count=1)[0]
    overwrite_table_rows(cat, 'bronze.raw_poi_events', [old_poi, bronze(count=1,day=11,name='Future name')[0]])
    pins = pin_snapshots(cat, SOURCE_TABLES)
    # B changes both the live name and the geometry; A must still classify this point.
    new_id = str(uuid.uuid4())
    with conn.cursor() as cur:
        cur.execute("UPDATE administrative_units SET is_current=FALSE,effective_to='2026-12-11'")
        cur.execute("""INSERT INTO administrative_units(id,unit_code,name,normalized_name,level_type,sub_type,version,effective_from,boundary_geom)
          VALUES(%s::uuid,'48','Live B','live b','PROVINCE_CITY','MUNICIPALITY','B','2026-12-11',
          ST_GeogFromText('MULTIPOLYGON(((109 17,109.5 17,109.5 17.5,109 17.5,109 17)))'))""", (new_id,))
    conn.commit()
    overwrite_table_rows(cat, 'bronze.raw_admin_units_vn', [old_admin, {**old_admin,
        'name':'Live B', 'version':'B', 'effective_from':date(2026,12,11)}])
    selection = dict(source_name=old_poi['source_name'], province_code='48',
        start_date='2026-12-10T00:00:00+00:00', end_date='2026-12-11T00:00:00+00:00',
        source_snapshot_id=pins['bronze.raw_poi_events'], ingestion_ids=[old_poi['ingestion_id']])
    dq = silver.run_silver_transform_and_dq(conn,settings,source_snapshots=pins,source_filter=selection)
    [destination] = read_table_rows(cat, 'silver.destinations', snapshot_id=dq['silver_snapshots']['silver.destinations'])
    assert destination['admin_unit_id'] == old_id
    release = runner.run_dbt_gold_marts(conn,settings,dbt_bin=str(ROOT/'.venv/bin/dbt'),
        source_snapshots=dq['source_snapshots'],silver_snapshots=dq['silver_snapshots'],
        dq_evidence=dq['dq_evidence'],schema_evidence=dq['schema_evidence'])
    assert release['source_filter'] == selection
    assert read_release_table(cat,release,'gold.dim_destination')[0]['canonical_name'] == 'Known old 0'
    [admin] = read_release_table(cat,release,'gold.dim_administrative_unit')
    assert (admin['admin_unit_id'],admin['name'],admin['version'],admin['is_current'],admin['effective_to']) == (old_id,'Pinned Da Nang','test',True,None)


def test_gold_history_ignores_unapproved_table_heads(setup):
    conn, cat, settings, _, _ = setup
    first = build(conn, cat, settings, bronze(count=1), 10)
    serving.sync_gold_to_postgis(conn, settings, release_id=first['release_id'])
    [original] = read_release_table(cat, first, 'gold.fct_poi_snapshot_daily')
    overwrite_table_rows(cat, 'gold.fct_poi_snapshot_daily', [{**original, 'date_key': 20000101}])
    second = build(conn, cat, settings, bronze(count=1, day=11), 11)
    assert {row['date_key'] for row in read_release_table(cat,second,'gold.fct_poi_snapshot_daily')} == {20261210,20261211}


def test_pinned_commune_geometry_and_missing_geometry_quarantine(setup):
    conn, cat, settings, _, _ = setup
    [province] = read_table_rows(cat, 'bronze.raw_admin_units_vn')
    commune_id = str(uuid.uuid4())
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO administrative_units(id,unit_code,name,normalized_name,level_type,sub_type,version,effective_from,parent_id)
            VALUES(%s::uuid,'48001','Pinned commune','pinned commune','COMMUNE_WARD_SPECIAL','WARD','test','2025-07-01',
            '0151c554-fa66-4e53-88b2-8635c34acd9a')""", (commune_id,))
    conn.commit()
    commune = {**province, 'unit_code':'48001', 'name':'Pinned commune',
        'level_type':'COMMUNE_WARD_SPECIAL', 'sub_type':'WARD', 'parent_code':'48'}
    overwrite_table_rows(cat, 'bronze.raw_admin_units_vn', [province,commune])
    overwrite_table_rows(cat, 'bronze.raw_poi_events', bronze(count=1))
    passed = silver.run_silver_transform_and_dq(conn, settings)
    [destination] = read_table_rows(cat,'silver.destinations')
    assert (destination['admin_unit_id'],destination['province_code']) == (commune_id,'48')
    overwrite_table_rows(cat, 'bronze.raw_admin_units_vn', [province,{**commune,'geometry_geojson':None}])
    with pytest.raises(ValueError, match='failure ratio'):
        silver.run_silver_transform_and_dq(conn,settings)
    assert cat.load_table('silver.destinations').current_snapshot().snapshot_id == passed['silver_snapshots']['silver.destinations']
    assert 'OUTSIDE_APPROVED_COMMUNE_GEOMETRY' in read_table_rows(cat,'quarantine.poi_quarantine')[0]['failure_reason']
