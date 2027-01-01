"""Actual PostgreSQL retry history and API visibility of retired release rows."""

import json
import os
import sys
import uuid
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services/api"))
from app.db.postgres import PostgresStore
from app.main import create_app
from app.modules.demo_ai.tools import GroundedTravelTools
from app.modules.trips.router import _validate_gold_destinations
from app.modules.guide_affiliate.router import _validate_gold_destinations_exist
from app.modules.finance.router import get_gold_reference_prices
from app.modules.rag.service import sync_rag_embeddings_db
from migrations.baseline import baseline_sql
from pipelines.tripmind_de.pipeline_control import execute_pipeline_attempt
from pipelines.tripmind_de.rag_embeddings_sync import sync_rag_embeddings
from pipelines.tripmind_de.settings import get_pipeline_settings

pytestmark = pytest.mark.skipif(not os.getenv("PHASE2_DATABASE_URL"), reason="Requires dedicated Phase2 PostgreSQL")
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def database():
    dsn = os.environ["PHASE2_DATABASE_URL"]
    schema = f"phase2_control_{uuid.uuid4().hex}"
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {} ").format(sql.Identifier(schema)))
    dsn = make_conninfo(dsn, options=f"-c search_path={schema},public")
    with psycopg.connect(dsn) as conn:
        for script in baseline_sql():
            conn.execute(script)
        conn.execute((ROOT / "sql/postgis/10_pipeline_attempts.sql").read_text())
        conn.execute((ROOT / "sql/postgis/11_redistribution_policy.sql").read_text())
        conn.execute((ROOT / "sql/postgis/12_rag_embedding_contract.sql").read_text())
        # The release migration adds this marker while preserving historical trip references.
        conn.execute("ALTER TABLE destinations ADD COLUMN serving_active BOOLEAN NOT NULL DEFAULT TRUE")
    yield dsn
    # Retain this fixture-owned schema for inspection; never drop user databases.


def test_failed_attempt_rolls_back_then_retry_persists_full_history_and_safe_alert(database):
    settings = replace(get_pipeline_settings(), database_url=database)
    def context(number):
        return {"dag_run": SimpleNamespace(run_id="test-retry", conf={"processing_date": "2026-12-12"}),
                "ti": SimpleNamespace(task_id="process", try_number=number)}
    def fail(conn, meta):
        conn.execute("INSERT INTO audit_logs(action,resource_type) VALUES ('ROLLED_BACK','phase2')")
        raise ValueError("must-never-log-secret-payload")
    with pytest.raises(ValueError):
        execute_pipeline_attempt(context(1), "test_retry", settings, fail)
    result = execute_pipeline_attempt(context(2), "test_retry", settings, lambda conn, meta: {"records_out": 1})
    assert result["attempt"] == 2
    with psycopg.connect(database) as conn:
        assert conn.execute("SELECT attempt,status,error_type FROM pipeline_attempts ORDER BY attempt").fetchall() == [
            (1, "FAILED", "ValueError"), (2, "SUCCESS", None),
        ]
        assert conn.execute("SELECT count(*) FROM audit_logs WHERE action='ROLLED_BACK'").fetchone()[0] == 0
        alerts = conn.execute("SELECT alert_code,metadata_json FROM system_alerts").fetchall()
        assert len(alerts) == 1 and alerts[0][0] == "PIPELINE_ATTEMPT_FAILED"
        assert "must-never-log" not in json.dumps(alerts)
        assert conn.execute("SELECT COUNT(DISTINCT run_id) FROM pipeline_attempts").fetchone()[0] == 1


def test_rag_chunks_name_the_province_of_a_ward(database):
    province_id, ward_id, destination_id, run_id = (str(uuid.uuid4()) for _ in range(4))
    with psycopg.connect(database) as conn:
        conn.execute("INSERT INTO pipeline_runs(id,dag_id,layer,status) VALUES (%s,'fixture','GOLD','SUCCESS')", (run_id,))
        for unit_id, code, name, level, kind, parent in (
            (province_id, "48", "Thành phố Đà Nẵng", "PROVINCE_CITY", "MUNICIPALITY", None),
            (ward_id, "20194", "Phường Hải Châu", "COMMUNE_WARD_SPECIAL", "WARD", province_id),
        ):
            conn.execute("""INSERT INTO administrative_units(id,unit_code,name,normalized_name,level_type,sub_type,parent_id,version,effective_from)
                VALUES (%s,%s,%s,lower(%s),%s,%s,%s,'test','2026-01-01')""", (unit_id, code, name, name, level, kind, parent))
        conn.execute("""INSERT INTO destinations (id,canonical_name,normalized_name,category,location,administrative_unit_id,
            province_code,verification_status,data_quality_score,primary_source,primary_source_record_id,serving_active,
            pipeline_run_id,collected_at,updated_at)
            VALUES(%s,'Bảo tàng','bao tang','CULTURE',ST_SetSRID(ST_MakePoint(108.2,16.05),4326)::geography,
            %s,'48','VERIFIED',90,'OSM_OVERPASS_GEOFABRIK',%s,TRUE,%s,NOW(),NOW())""",
            (destination_id, ward_id, destination_id, run_id))
    db = PostgresStore(database)
    try:
        sync_rag_embeddings_db(db)
        chunks = db.fetch_all("SELECT content, content_hash FROM knowledge_rag_chunks")
        assert len(chunks) == 1
        assert "Phường Hải Châu, Thành phố Đà Nẵng" in chunks[0]["content"]
    finally:
        db.close()
    with psycopg.connect(database) as conn:
        # Both writers must build the same text, or each one re-embeds what the other wrote.
        sync_rag_embeddings(conn)
        assert conn.execute("SELECT content_hash FROM knowledge_rag_chunks").fetchone()[0] == chunks[0]["content_hash"]


def test_retired_destination_is_hidden_from_search_nearby_detail_and_new_stops(database):
    admin_id = str(uuid.uuid4())
    active_id, retired_id = str(uuid.uuid4()), str(uuid.uuid4())
    with psycopg.connect(database) as conn:
        run_id = str(uuid.uuid4())
        conn.execute("INSERT INTO pipeline_runs(id,dag_id,layer,status) VALUES (%s,'fixture','GOLD','SUCCESS')", (run_id,))
        conn.execute("""INSERT INTO administrative_units(id,unit_code,name,normalized_name,level_type,sub_type,version,effective_from)
            VALUES (%s,'48','Đà Nẵng','da nang','PROVINCE_CITY','MUNICIPALITY','test','2026-01-01')""", (admin_id,))
        for destination_id, active in ((active_id, True), (retired_id, False)):
            conn.execute("""INSERT INTO destinations (id,canonical_name,normalized_name,category,location,administrative_unit_id,
                province_code,verification_status,data_quality_score,primary_source,primary_source_record_id,serving_active,
                pipeline_run_id,collected_at,updated_at)
                VALUES(%s,'Chùa Biển','chua bien','CULTURE',ST_SetSRID(ST_MakePoint(108.2,16.05),4326)::geography,
                %s,'48','VERIFIED',55,'OSM_OVERPASS_GEOFABRIK',%s,%s,%s,NOW(),NOW())""",
                (destination_id, admin_id, destination_id, active, run_id))
    db = PostgresStore(database)
    app = create_app()
    app.state.db = db
    class RateStore:
        def incr_with_ttl(self, *args, **kwargs):
            return 1
        def get_json(self, *args):
            return None
        def set_json(self, *args, **kwargs):
            pass
    app.state.redis = RateStore()
    try:
        client = TestClient(app)
        search = client.get("/api/v1/destinations").json()
        assert search["total"] == 1 and search["items"][0]["destination_id"] == active_id
        nearby = client.get("/api/v1/destinations/nearby?lat=16.05&lng=108.2").json()
        assert nearby["total"] == 1 and nearby["items"][0]["destination_id"] == active_id
        assert client.get(f"/api/v1/destinations/{retired_id}").status_code == 404
        _validate_gold_destinations(db, [active_id])
        with pytest.raises(Exception) as caught:
            _validate_gold_destinations(db, [retired_id])
        assert caught.value.status == 422
        tools = GroundedTravelTools(db=db, valhalla_url="http://127.0.0.1:1", redis_store=None)
        assert not tools.validate_itinerary([retired_id])
        assert {row["destination_id"] for row in tools.search_gold_destinations()} == {active_id}
        request = SimpleNamespace(app=app)
        prices = get_gold_reference_prices(request, province_code=None, q=None, limit=20)
        assert {row["destination_id"] for row in prices["items"]} == {active_id}
        with pytest.raises(Exception) as caught:
            _validate_gold_destinations_exist(db, [retired_id])
        assert caught.value.status == 400
        sync_rag_embeddings_db(db)
        assert {row["id"] for row in db.fetch_all("SELECT destination_id::text AS id FROM knowledge_rag_chunks")} == {active_id}
    finally:
        db.close()
