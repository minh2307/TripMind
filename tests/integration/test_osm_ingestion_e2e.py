"""Real PostGIS/Iceberg boundary with deterministic external Overpass responses."""

import os
import uuid
from datetime import datetime, timezone

import httpx
import psycopg
import pytest

from pipelines.tripmind_de.bronze_ingestion import get_watermark
from pipelines.tripmind_de.contracts import enforce_tos_gate
from pipelines.tripmind_de.osm_connector import OSMConnector, SOURCE_NAME, ingest_osm, watermark_scope
from pipelines.tripmind_de.settings import get_pipeline_settings

pytestmark = pytest.mark.skipif(os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Requires disposable lakehouse stack")


def test_osm_replay_failed_response_and_cross_batch_rate_limit():
    settings = get_pipeline_settings()
    bbox = (16.059, 108.219, 16.061, 108.221)
    element = {
        "type": "node",
        "id": int(uuid.uuid4().hex[:12], 16),
        "lat": 16.06,
        "lon": 108.22,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "tags": {"name": "OSM integration fixture", "tourism": "museum"},
    }
    response = {"elements": [element]}
    with psycopg.connect(settings.database_url) as conn:
        source = enforce_tos_gate(conn, SOURCE_NAME)
        with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=response))) as client:
            first = ingest_osm(conn, settings, bbox, "48", connector=OSMConnector(client=client))
            second = ingest_osm(conn, settings, bbox, "48", connector=OSMConnector(client=client), replay=True)
        assert first["records_inserted_iceberg"] == 1
        assert second["records_inserted_iceberg"] == 0
        scope = watermark_scope("48", bbox)
        before = get_watermark(conn, source["id"], scope)
        with conn.cursor() as cur:
            cur.execute(
                "SELECT started_at FROM pipeline_runs WHERE source_id = %s::uuid AND dag_id = 'osm_overpass_request' ORDER BY started_at DESC LIMIT 2",
                (source["id"],),
            )
            times = cur.fetchall()
        assert (times[0][0] - times[1][0]).total_seconds() >= 60 / source["rate_limit_rpm"] - 0.01
        with httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json={"remark": "runtime timeout", **response})
            )
        ) as client:
            with pytest.raises(ValueError, match="partial"):
                ingest_osm(conn, settings, bbox, "48", connector=OSMConnector(client=client))
        assert get_watermark(conn, source["id"], scope) == before
        with conn.cursor() as cur:
            cur.execute(
                "SELECT status FROM pipeline_runs WHERE source_id = %s::uuid AND dag_id = 'osm_overpass_request' ORDER BY started_at DESC LIMIT 1",
                (source["id"],),
            )
            assert cur.fetchone()[0] == "FAILED"
