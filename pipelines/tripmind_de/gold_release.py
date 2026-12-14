"""Immutable, evidence-backed release manifests and exact Iceberg time travel."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from typing import Any

from pipelines.tripmind_de.lakehouse import append_idempotent, read_table_rows

SOURCE_TABLES = ('bronze.raw_poi_events', 'bronze.raw_admin_units_vn', 'bronze.stream_search_telemetry',
                 'bronze.stream_affiliate_clicks', 'quarantine.poi_quarantine')
SILVER_TABLES = ('silver.destinations', 'silver.destination_aliases', 'silver.destination_source_mappings')
GOLD_TABLES = tuple('gold.' + name for name in (
    'dim_administrative_unit', 'dim_data_source', 'dim_date', 'dim_destination', 'dim_affiliate_partner',
    'fct_poi_snapshot_daily', 'fct_provincial_coverage', 'fct_data_quality_run',
    'fct_search_demand_daily', 'fct_affiliate_attribution_daily',
))


class ReleaseValidationError(ValueError):
    """A release lacks immutable snapshots or successful check evidence."""


def pin_snapshots(catalog: Any, identifiers) -> dict[str, int]:
    result = {}
    for identifier in identifiers:
        snapshot = catalog.load_table(identifier).current_snapshot()
        if snapshot is None:
            raise ReleaseValidationError(f'Missing snapshot: {identifier}')
        result[identifier] = snapshot.snapshot_id
    return result


def validate_release(catalog: Any, release: dict[str, Any]) -> None:
    if release.get('status') != 'PASS' or not release.get('run_id'):
        raise ReleaseValidationError('Release is not approved')
    for group, required in (('source_snapshots', SOURCE_TABLES),
                            ('silver_snapshots', SILVER_TABLES), ('gold_snapshots', GOLD_TABLES)):
        snapshots = release.get(group, {})
        if not set(required).issubset(snapshots):
            raise ReleaseValidationError(f'Incomplete {group}')
        for table, snapshot_id in snapshots.items():
            if type(snapshot_id) is not int or snapshot_id <= 0:
                raise ReleaseValidationError(f'An exact snapshot ID is required: {table}')
            if catalog.load_table(table).snapshot_by_id(snapshot_id) is None:
                raise ReleaseValidationError(f'Unknown snapshot: {table}/{snapshot_id}')
    for gate in ('dq', 'schema', 'dbt', 'volume'):
        evidence = release.get('evidence', {}).get(gate, {})
        if (evidence.get('status') != 'PASS' or not evidence.get('run_id')
                or not isinstance(evidence.get('artifact'), str) or not evidence['artifact'].strip()
                or not isinstance(evidence.get('metrics'), dict) or not evidence['metrics']):
            raise ReleaseValidationError(f'Missing successful {gate} evidence')
    dq = release['evidence']['dq']['metrics']
    statistics = dq.get('ge_statistics', {})
    if (statistics.get('evaluated_expectations', 0) <= 0 or statistics.get('unsuccessful_expectations') != 0
            or not all(key in dq for key in ('evaluated_count', 'failed_count', 'failure_ratio', 'threshold'))
            or not 0 <= dq['failure_ratio'] <= dq['threshold'] <= 1):
        raise ReleaseValidationError('DQ execution evidence is incomplete or failed')
    if release['evidence']['schema']['metrics'].get('schema_compatible') is not True:
        raise ReleaseValidationError('Schema compatibility evidence is missing')
    dbt_metrics = release['evidence']['dbt']['metrics']
    if dbt_metrics.get('models') != len(GOLD_TABLES) or dbt_metrics.get('checks', 0) <= len(GOLD_TABLES):
        raise ReleaseValidationError('dbt model/test execution evidence is incomplete')
    volume = release['evidence']['volume']['metrics']
    silver_rows = read_table_rows(catalog, 'silver.destinations', snapshot_id=release['silver_snapshots']['silver.destinations'])
    if (volume.get('incoming') != len(silver_rows) or volume.get('anomalies') != 0
            or not 0 <= volume.get('drop_threshold', -1) <= 1):
        raise ReleaseValidationError('Volume execution evidence is incomplete or failed')
    for gate in ('dq', 'schema'):
        checked = release['evidence'][gate]
        if checked.get('silver_snapshots') != release['silver_snapshots']:
            raise ReleaseValidationError(f'{gate} evidence belongs to different Silver snapshots')
        sources = checked.get('source_snapshots', {})
        if ('bronze.raw_poi_events' not in sources or
                any(release['source_snapshots'].get(table) != snapshot for table, snapshot in sources.items())):
            raise ReleaseValidationError(f'{gate} evidence belongs to different source snapshots')
    if release['evidence']['dq']['run_id'] != release['evidence']['schema']['run_id']:
        raise ReleaseValidationError('DQ and schema checks belong to different Silver runs')
    for gate in ('dbt', 'volume'):
        checked = release['evidence'][gate]
        if checked['run_id'] != release['run_id'] or checked.get('silver_snapshots') != release['silver_snapshots']:
            raise ReleaseValidationError(f'{gate} evidence belongs to a different build')
    dbt = release['evidence']['dbt']
    if dbt.get('gold_snapshots') != release['gold_snapshots'] or dbt.get('source_snapshots') != release['source_snapshots']:
        raise ReleaseValidationError('dbt evidence does not bind the tested build snapshots')
    if any('latest' in release['evidence'][gate]['artifact'].lower() for gate in ('dq', 'schema', 'dbt', 'volume')):
        raise ReleaseValidationError('Evidence artifact references must be immutable')
    selection = release.get('source_filter')
    if any(release['evidence'][gate].get('source_filter') != selection for gate in ('dq', 'schema', 'dbt', 'volume')):
        raise ReleaseValidationError('Source filter does not match the approved build evidence')
    if selection is not None:
        from pipelines.tripmind_de.silver_transform_dq import select_source_filter
        select_source_filter(read_table_rows(catalog, 'bronze.raw_poi_events',
            snapshot_id=release['source_snapshots']['bronze.raw_poi_events']), selection,
            release['source_snapshots']['bronze.raw_poi_events'])
        allowed = set(selection['ingestion_ids'])
        mappings = read_table_rows(catalog, 'silver.destination_source_mappings',
            snapshot_id=release['silver_snapshots']['silver.destination_source_mappings'])
        if any(row['ingestion_id'] not in allowed for row in mappings):
            raise ReleaseValidationError('Silver mappings exceed the approved historical source filter')
    date.fromisoformat(str(release['processing_date']))


def build_release(catalog: Any, *, run_id: str, processing_date: date | str,
                  source_snapshots: dict[str, int], silver_snapshots: dict[str, int],
                  gold_snapshots: dict[str, int], evidence: dict[str, dict],
                  source_filter: dict | None = None) -> dict[str, Any]:
    release = dict(run_id=run_id, processing_date=str(processing_date), status='PASS',
                   source_snapshots=source_snapshots, silver_snapshots=silver_snapshots,
                   gold_snapshots=gold_snapshots, evidence=evidence)
    if source_filter is not None:
        release["source_filter"] = source_filter
    validate_release(catalog, release)
    encoded = json.dumps(release, sort_keys=True, separators=(',', ':'))
    release['release_id'] = hashlib.sha256(encoded.encode()).hexdigest()
    append_idempotent(catalog, 'gold.release_manifests', [dict(
        release_id=release['release_id'], run_id=run_id, processing_date=date.fromisoformat(str(processing_date)),
        status='PASS', manifest_json=json.dumps(release, sort_keys=True),
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )], ('release_id',))
    return release


def list_releases(catalog: Any) -> list[dict[str, Any]]:
    return [json.loads(row['manifest_json']) for row in read_table_rows(catalog, 'gold.release_manifests')]


def load_release(catalog: Any, release_id: str) -> dict[str, Any]:
    if len(release_id) != 64:
        raise ReleaseValidationError('An immutable release ID is required')
    matches = [release for release in list_releases(catalog) if release['release_id'] == release_id]
    if len(matches) != 1:
        raise ReleaseValidationError('Unknown or ambiguous release')
    release = matches[0]
    validate_release(catalog, release)
    encoded = json.dumps({k: v for k, v in release.items() if k != 'release_id'}, sort_keys=True, separators=(',', ':'))
    if hashlib.sha256(encoded.encode()).hexdigest() != release_id:
        raise ReleaseValidationError('Manifest integrity check failed')
    return release


def read_release_table(catalog: Any, release: dict[str, Any], identifier: str) -> list[dict[str, Any]]:
    snapshots = {**release['source_snapshots'], **release['silver_snapshots'], **release['gold_snapshots']}
    if identifier not in snapshots:
        raise ReleaseValidationError(f'Table was not pinned: {identifier}')
    return read_table_rows(catalog, identifier, snapshot_id=snapshots[identifier])


def query_snapshot(catalog: Any, identifier: str, *, snapshot_id: int | None = None,
                   timestamp: int | str | None = None) -> list[dict[str, Any]]:
    if (snapshot_id is None) == (timestamp is None):
        raise ReleaseValidationError('Choose exactly one snapshot ID or timestamp')
    table = catalog.load_table(identifier)
    if timestamp is not None:
        millis = (int(datetime.fromisoformat(timestamp.replace('Z', '+00:00')).timestamp() * 1000)
                  if isinstance(timestamp, str) else timestamp)
        candidates = [snapshot for snapshot in table.snapshots() if snapshot.timestamp_ms <= millis]
        if not candidates:
            raise ReleaseValidationError('No snapshot at or before timestamp')
        snapshot_id = max(candidates, key=lambda snapshot: snapshot.timestamp_ms).snapshot_id
    if type(snapshot_id) is not int or table.snapshot_by_id(snapshot_id) is None:
        raise ReleaseValidationError('Unknown snapshot ID')
    return read_table_rows(catalog, identifier, snapshot_id=snapshot_id)


GRAINS = {
    'gold.dim_administrative_unit': ('admin_unit_sk',), 'gold.dim_destination': ('destination_sk',),
    'gold.dim_data_source': ('source_sk',), 'gold.dim_date': ('date_key',),
    'gold.dim_affiliate_partner': ('partner_sk',), 'gold.fct_data_quality_run': ('run_id',),
    'gold.fct_poi_snapshot_daily': ('date_key', 'destination_sk'),
    'gold.fct_provincial_coverage': ('date_key', 'province_unit_sk'),
    'gold.fct_search_demand_daily': ('date_key', 'admin_unit_sk', 'category'),
    'gold.fct_affiliate_attribution_daily': ('date_key', 'admin_unit_sk', 'partner_sk', 'service_group',
                                             'attribution_type', 'creator_guide_id'),
}


def merge_history(identifier: str, previous: list[dict], incoming: list[dict], *, processing_date: date | None = None) -> list[dict]:
    """Replace recomputed daily partitions; keep earlier days and referenced dimension keys."""
    grain = GRAINS[identifier]
    if identifier.startswith('gold.fct_') and identifier != 'gold.fct_data_quality_run':
        dates = {row['date_key'] for row in incoming}
        if processing_date and identifier in ('gold.fct_poi_snapshot_daily', 'gold.fct_provincial_coverage'):
            dates.add(int(processing_date.strftime('%Y%m%d')))
        previous = [row for row in previous if row['date_key'] not in dates]
    rows = {tuple(row.get(key) for key in grain): row for row in previous}
    for row in incoming:
        rows[tuple(row.get(key) for key in grain)] = row
    return list(rows.values())
