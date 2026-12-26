"""Publish approved, pinned Gold releases atomically and retry downstream cache work."""
from __future__ import annotations

import json
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

import redis

from pipelines.tripmind_de.gold_release import ReleaseValidationError, load_release, read_release_table
from pipelines.tripmind_de.lakehouse import get_iceberg_catalog
from pipelines.tripmind_de.observability import observed_pipeline, pipeline_run_id
from pipelines.tripmind_de.rag_embeddings_sync import sync_rag_embeddings
from pipelines.tripmind_de.settings import PipelineSettings


class VolumeAnomalyError(RuntimeError):
    """Provincial POI loss exceeded the configured publication threshold."""


_POLICY_RANK = {"PUBLIC_OK": 0, "ATTRIBUTION_REQUIRED": 1, "INTERNAL_ONLY": 2}


def _strictest_policy(policies: list[str | None]) -> str:
    best = "PUBLIC_OK"
    best_rank = 0
    for policy in policies:
        if policy in _POLICY_RANK and _POLICY_RANK[policy] > best_rank:
            best = policy
            best_rank = _POLICY_RANK[policy]
    return best


def check_volume_anomaly(db_conn: Any, incoming_destinations: list[dict[str, Any]],
                         drop_threshold: float) -> list[dict[str, Any]]:
    with db_conn.cursor() as cur:
        cur.execute("SELECT province_code, COUNT(*)::int FROM destinations WHERE serving_active GROUP BY province_code")
        existing = dict(cur.fetchall())
    incoming = Counter(row['province_code'] for row in incoming_destinations)
    return [dict(province_code=province, previous_count=count, incoming_count=incoming.get(province, 0),
                 drop_ratio=round((count - incoming.get(province, 0)) / count, 4))
            for province, count in existing.items() if count > 0 and
            (count - incoming.get(province, 0)) / count > drop_threshold]


def active_release_id(db_conn: Any) -> str:
    with db_conn.cursor() as cur:
        cur.execute("SELECT release_id FROM gold_publication WHERE singleton")
        row = cur.fetchone()
    if not row:
        raise ReleaseValidationError('No approved release has been published')
    return row[0]


def validate_lineage(catalog: Any, release: dict, destinations: list[dict], mappings: list[dict],
                      source_ids: dict[str, str]) -> list[dict]:
    """Resolve every contributor to an actual row of the pinned Bronze snapshot."""
    bronze = read_release_table(catalog, release, 'bronze.raw_poi_events')
    index = {row['ingestion_id']: row for row in bronze}
    incoming = {row['destination_id']: row for row in destinations}
    covered = set()
    validated = []
    primary_covered = set()
    for mapping in mappings:
        if mapping['destination_id'] not in incoming:
            raise ReleaseValidationError('Mapping refers to a POI outside the approved Silver snapshot')
        if mapping['source_name'] not in source_ids:
            raise ReleaseValidationError('Unknown lineage source')
        row = index.get(mapping.get('ingestion_id'))
        if not row or any(row[field] != mapping.get(field) for field in ('source_name', 'source_record_id', 'payload_checksum')):
            raise ReleaseValidationError('Missing or inconsistent Bronze ingestion mapping')
        snapshot_id = release['source_snapshots']['bronze.raw_poi_events']
        validated.append({**mapping, 'bronze_object_uri':
                          f"iceberg://bronze.raw_poi_events/snapshots/{snapshot_id}/rows/{row['ingestion_id']}"})
        covered.add(mapping['destination_id'])
        dest = incoming[mapping['destination_id']]
        if (mapping['source_name'],mapping['source_record_id']) == (dest.get('primary_source'),dest.get('primary_source_record_id')):
            primary_covered.add(mapping['destination_id'])
    if covered != set(incoming):
        raise ReleaseValidationError('Every published POI must have Bronze lineage')
    if any(key not in primary_covered for key,row in incoming.items() if 'primary_source' in row):
        raise ReleaseValidationError('Every published POI primary source must have Bronze lineage')
    return validated


def _alert(db_conn, run_id, code, error_type, metadata):
    with db_conn.cursor() as cur:
        cur.execute("""INSERT INTO system_alerts (pipeline_run_id,severity,alert_code,message,metadata_json)
                       VALUES (%s::uuid,'CRITICAL',%s,%s,%s::jsonb)""",
                    (run_id, code, error_type, json.dumps(metadata)))


def retry_cache_invalidations(db_conn: Any, settings: PipelineSettings) -> dict[str, Any]:
    """Drain the durable post-commit cache outbox; failures remain pending and produce alerts."""
    with db_conn.cursor() as cur:
        cur.execute("SELECT release_id,pipeline_run_id::text FROM gold_cache_invalidations WHERE status='PENDING'")
        pending = cur.fetchall()
    failed = 0
    for release_id, run_id in pending:
        client = None
        try:
            client = redis.Redis.from_url(settings.redis_url, decode_responses=True, socket_timeout=2.0,
                                           socket_connect_timeout=2.0)
            keys = [key for pattern in ('gold:*', 'rag:*') for key in client.scan_iter(match=pattern)]
            if keys:
                client.delete(*keys)
            state, error = 'SUCCESS', None
        except Exception as exc:
            failed += 1
            state, error = 'PENDING', type(exc).__name__
            _alert(db_conn, run_id, 'GOLD_CACHE_INVALIDATION_FAILED', error, {'release_id': release_id})
        finally:
            if client:
                client.close()
        with db_conn.cursor() as cur:
            cur.execute("""UPDATE gold_cache_invalidations SET status=%s,attempts=attempts+1,
                           last_error_type=%s,updated_at=NOW() WHERE release_id=%s""", (state,error,release_id))
        db_conn.commit()
    return {'attempted': len(pending), 'pending': failed, 'status': 'RETRY_PENDING' if failed else 'SUCCESS'}


@observed_pipeline('dag_gold_serving_sync')
def sync_gold_to_postgis(db_conn: Any, settings: PipelineSettings, *, release_id: str,
                         dag_id: str = 'dag_gold_serving_sync', catalog=None) -> dict[str, Any]:
    """Gate exact tested inputs, atomically publish, and retain removed POIs as tombstones."""
    catalog = catalog or get_iceberg_catalog(settings)
    release = load_release(catalog, release_id)
    if release.get('source_filter'):
        raise ReleaseValidationError('Scoped historical releases are query-only; they cannot replace national serving')
    with db_conn.cursor() as cur:
        cur.execute("""SELECT dq.passed,dq.schema_drift_detected,pr.status FROM data_quality_runs dq
                       JOIN pipeline_runs pr ON pr.id=dq.pipeline_run_id
                       WHERE dq.pipeline_run_id=%s::uuid AND dq.suite_name='silver_destination_contract'
                       ORDER BY dq.created_at DESC LIMIT 1""", (release['evidence']['dq']['run_id'],))
        checked = cur.fetchone()
    if not checked or not checked[0] or checked[1] or checked[2] != 'SUCCESS':
        raise ReleaseValidationError('Persisted DQ/schema checks do not approve this Silver run')
    destinations = read_release_table(catalog, release, 'silver.destinations')
    aliases = read_release_table(catalog, release, 'silver.destination_aliases')
    mappings = read_release_table(catalog, release, 'silver.destination_source_mappings')
    gold = {row['destination_id']: row for row in read_release_table(catalog, release, 'gold.dim_destination')}
    for row in destinations:
        if row['destination_id'] not in gold or gold[row['destination_id']]['canonical_name'] != row['canonical_name']:
            raise ReleaseValidationError('Gold and Silver release contents disagree')
    run_id = pipeline_run_id()
    with db_conn.cursor() as cur:
        cur.execute("""INSERT INTO pipeline_runs(id,dag_id,layer,status,records_in)
                       VALUES (%s::uuid,%s,'SERVING_SYNC','RUNNING',%s)""", (run_id,dag_id,len(destinations)))
    db_conn.commit()
    try:
        with db_conn.cursor() as cur:
            # Serialize publishers so volume comparisons and the active pointer use the same DB state.
            cur.execute("SELECT pg_advisory_xact_lock(731991)")
            cur.execute("SELECT source_name, id::text, COALESCE(redistribution_policy, 'PUBLIC_OK') FROM data_sources")
            source_rows = cur.fetchall()
            source_ids: dict[str, str] = {}
            source_policies: dict[str, str] = {}
            for row in source_rows:
                source_ids[row[0]] = row[1]
                source_policies[row[0]] = row[2] if len(row) > 2 else "PUBLIC_OK"
            mappings = validate_lineage(catalog, release, destinations, mappings, source_ids)
            dest_sources: dict[str, list[str]] = {}
            for mapping in mappings:
                dest_sources.setdefault(mapping["destination_id"], []).append(mapping["source_name"])
            anomalies = check_volume_anomaly(db_conn, destinations, settings.volume_anomaly_drop_threshold)
            if anomalies:
                raise VolumeAnomalyError(json.dumps(anomalies))
            now_ts = datetime.now(timezone.utc).replace(tzinfo=None)
            stale_cutoff = now_ts - timedelta(days=settings.freshness_sla_days)
            incoming_ids: list[str] = []
            for dest in destinations:
                dest_id = dest["destination_id"]
                incoming_ids.append(dest_id)
                updated_at = dest["updated_at"]
                if isinstance(updated_at, datetime) and updated_at.tzinfo is not None:
                    updated_at = updated_at.astimezone(timezone.utc).replace(tzinfo=None)
                is_stale = updated_at < stale_cutoff or dest["verification_status"] == "STALE"
                policy = _strictest_policy(
                    [
                        dest.get("redistribution_policy"),
                        source_policies.get(dest["primary_source"]),
                        *(source_policies.get(src) for src in dest_sources.get(dest_id, [])),
                    ]
                )

                cur.execute(
                    """
                    INSERT INTO destinations (
                        id, canonical_name, normalized_name, category, location,
                        administrative_unit_id, province_code, opening_hours_json,
                        estimated_ticket_price_vnd, verification_status, data_quality_score,
                        primary_source, primary_source_record_id, is_stale,
                        pipeline_run_id, collected_at, updated_at, description, serving_active, release_id,
                        redistribution_policy
                    )
                    VALUES (
                        %s::uuid, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography,
                        %s::uuid, %s, %s::jsonb,
                        %s, %s, %s,
                        %s, %s, %s,
                        %s::uuid, NOW(), %s, %s, TRUE, %s,
                        %s
                    )
                    ON CONFLICT (id) DO UPDATE SET
                        canonical_name = EXCLUDED.canonical_name,
                        normalized_name = EXCLUDED.normalized_name,
                        category = EXCLUDED.category,
                        location = EXCLUDED.location,
                        administrative_unit_id = EXCLUDED.administrative_unit_id,
                        province_code = EXCLUDED.province_code,
                        opening_hours_json = EXCLUDED.opening_hours_json,
                        estimated_ticket_price_vnd = EXCLUDED.estimated_ticket_price_vnd,
                        verification_status = EXCLUDED.verification_status,
                        data_quality_score = EXCLUDED.data_quality_score,
                        primary_source = EXCLUDED.primary_source,
                        primary_source_record_id = EXCLUDED.primary_source_record_id,
                        is_stale = EXCLUDED.is_stale,
                        pipeline_run_id = EXCLUDED.pipeline_run_id,
                        updated_at = EXCLUDED.updated_at,
                        description = EXCLUDED.description,
                        serving_active = TRUE, release_id = EXCLUDED.release_id,
                        redistribution_policy = EXCLUDED.redistribution_policy
                    """,
                    (
                        dest_id,
                        dest["canonical_name"],
                        dest["normalized_name"],
                        dest["category"],
                        float(dest["longitude"]),
                        float(dest["latitude"]),
                        dest["admin_unit_id"],
                        dest["province_code"],
                        dest.get("opening_hours_json"),
                        dest.get("estimated_ticket_price_vnd"),
                        "STALE" if is_stale else dest["verification_status"],
                        int(dest["data_quality_score"]),
                        dest["primary_source"],
                        dest["primary_source_record_id"],
                        is_stale,
                        run_id,
                        updated_at, dest.get("description"), release_id, policy,
                    ),
                )

            cur.execute("UPDATE destinations SET serving_active=FALSE,release_id=%s WHERE NOT (id=ANY(%s::uuid[]))",
                        (release_id, incoming_ids))
            cur.execute("DELETE FROM destination_aliases WHERE destination_id=ANY(%s::uuid[])", (incoming_ids,))
            cur.execute("DELETE FROM destination_source_mappings WHERE destination_id=ANY(%s::uuid[])", (incoming_ids,))
            for alias in aliases:
                if alias['destination_id'] not in incoming_ids:
                    raise ReleaseValidationError('Alias outside approved release')
                cur.execute("""INSERT INTO destination_aliases(destination_id,alias_name,normalized_alias,source_name)
                               VALUES (%s::uuid,%s,%s,%s) ON CONFLICT(destination_id,normalized_alias) DO NOTHING""",
                            (alias['destination_id'],alias['alias_name'],alias['normalized_alias'],alias['source_name']))
            for mapping in mappings:
                cur.execute("""INSERT INTO destination_source_mappings(destination_id,source_id,source_record_id,
                               license_type,bronze_object_uri,collected_at,pipeline_run_id)
                               VALUES(%s::uuid,%s::uuid,%s,%s,%s,%s,%s::uuid)
                               ON CONFLICT(destination_id,source_id,source_record_id) DO NOTHING""",
                            (mapping['destination_id'],source_ids[mapping['source_name']],mapping['source_record_id'],
                             mapping['license_type'],mapping['bronze_object_uri'],mapping['collected_at'],run_id))
                lineage_key = f"{release_id}:{mapping['destination_id']}:{mapping['ingestion_id']}"
                cur.execute("""INSERT INTO data_lineage_records(id,destination_id,pipeline_run_id,bronze_object_uri,
                               silver_record_id,gold_snapshot_id,release_id,bronze_snapshot_id,bronze_ingestion_id,
                               source_name,source_record_id)
                               VALUES(%s::uuid,%s::uuid,%s::uuid,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(id) DO NOTHING""",
                            (str(uuid.uuid5(uuid.NAMESPACE_URL,lineage_key)),mapping['destination_id'],run_id,
                             mapping['bronze_object_uri'],mapping['destination_id'],
                             str(release['gold_snapshots']['gold.dim_destination']),release_id,
                             release['source_snapshots']['bronze.raw_poi_events'],mapping['ingestion_id'],
                             mapping['source_name'],mapping['source_record_id']))
            cur.execute("""INSERT INTO gold_publication(singleton,release_id,pipeline_run_id) VALUES(TRUE,%s,%s::uuid)
                           ON CONFLICT(singleton) DO UPDATE SET release_id=EXCLUDED.release_id,
                           pipeline_run_id=EXCLUDED.pipeline_run_id,published_at=NOW()""", (release_id,run_id))
            cur.execute("""INSERT INTO gold_cache_invalidations(release_id,pipeline_run_id,status) VALUES(%s,%s::uuid,'PENDING')
                           ON CONFLICT(release_id) DO UPDATE SET status='PENDING',pipeline_run_id=EXCLUDED.pipeline_run_id""",
                        (release_id,run_id))
            cur.execute("UPDATE pipeline_runs SET status='SUCCESS',records_out=%s,finished_at=NOW() WHERE id=%s::uuid",
                        (len(destinations),run_id))
        db_conn.commit()
    except Exception as exc:
        db_conn.rollback()
        code = 'VOLUME_ANOMALY' if isinstance(exc, VolumeAnomalyError) else 'GOLD_PUBLICATION_FAILED'
        details = {'release_id':release_id}
        if isinstance(exc,VolumeAnomalyError):
            details.update(anomalies=json.loads(str(exc)),drop_threshold=settings.volume_anomaly_drop_threshold)
        _alert(db_conn,run_id,code,type(exc).__name__,details)
        with db_conn.cursor() as cur:
            cur.execute("UPDATE pipeline_runs SET status=%s,error_message=%s,finished_at=NOW() WHERE id=%s::uuid",
                        ('BLOCKED_ANOMALY' if isinstance(exc,VolumeAnomalyError) else 'FAILED',type(exc).__name__,run_id))
        db_conn.commit()
        raise
    rag_result = {'chunks_upserted':0}
    rag_error = None
    try:
        rag_result = sync_rag_embeddings(db_conn)
    except Exception as exc:
        db_conn.rollback()
        rag_error = type(exc).__name__
        _alert(db_conn,run_id,'GOLD_RAG_SYNC_FAILED',rag_error,{'release_id':release_id})
        db_conn.commit()
    cache = retry_cache_invalidations(db_conn,settings)
    if rag_error or cache['pending']:
        with db_conn.cursor() as cur:
            cur.execute("UPDATE pipeline_runs SET status='PARTIAL',error_message=%s WHERE id=%s::uuid",
                        (rag_error or 'Cache invalidation pending',run_id))
        db_conn.commit()
    if rag_error:
        raise RuntimeError('Gold was published; RAG synchronization requires retry')
    return {'pipeline_run_id':run_id,'release_id':release_id,'synced_destinations':len(destinations),
            'rag_chunks_upserted':rag_result['chunks_upserted'],
            'status': 'SUCCESS' if cache['pending']==0 else 'CACHE_RETRY_PENDING', 'cache':cache}


def refresh_destination_freshness(db_conn: Any, settings: PipelineSettings, *, now: datetime | None = None) -> dict[str, Any]:
    """Scheduled SLA sweep, independent of ingestion. SLA remains configurable pending D01 policy."""
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=settings.freshness_sla_days)
    with db_conn.cursor() as cur:
        cur.execute("""UPDATE destinations SET is_stale=TRUE,verification_status='STALE'
                       WHERE serving_active AND NOT is_stale AND updated_at < %s""", (cutoff,))
        changed = cur.rowcount
        if changed:
            cur.execute("""INSERT INTO gold_cache_invalidations(release_id,pipeline_run_id,status)
                           SELECT release_id,pipeline_run_id,'PENDING' FROM gold_publication
                           ON CONFLICT(release_id) DO UPDATE SET status='PENDING'""")
    db_conn.commit()
    cache = retry_cache_invalidations(db_conn,settings) if changed else {'status':'SUCCESS','pending':0}
    return {'stale_updated':changed,'cache':cache}


def restore_release(db_conn: Any, settings: PipelineSettings, release_id: str, *, catalog=None) -> dict[str, Any]:
    """Atomically restore serving and its approved Gold snapshot pointer."""
    catalog = catalog or get_iceberg_catalog(settings)
    release = load_release(catalog, release_id)
    # Readers resolve every table through this one approved release, never mutable heads.
    result = sync_gold_to_postgis(db_conn, settings, release_id=release_id, catalog=catalog)
    return {**result, 'restored_gold_snapshots': release['gold_snapshots']}
