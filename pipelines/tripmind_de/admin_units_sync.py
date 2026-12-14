"""Immutable administrative releases: Bronze first, atomic two-tier SCD2 publication."""

from __future__ import annotations

import gzip
import json
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from pyiceberg.types import StringType

from pipelines.tripmind_de.contracts import enforce_tos_gate
from pipelines.tripmind_de.lakehouse import append_idempotent, get_iceberg_catalog, read_table_rows
from pipelines.tripmind_de.observability import observed_pipeline
from pipelines.tripmind_de.source_control import source_lock
from pipelines.tripmind_de.settings import PipelineSettings
from pipelines.tripmind_de.text_utils import compute_payload_checksum, normalize_vi_text

SOURCE_NAME = "GSO_GADM_VN"  # Preserve existing registry identity; contract describes approved HDX/NSO provenance.


def load_admin_units_dataset(
    dataset_path: Path | None = None, settings: PipelineSettings | None = None
) -> dict[str, Any]:
    if dataset_path is None:
        assert settings is not None
        dataset_path = settings.repo_root / "pipelines/data/admin_units_vn_2026.json.gz"
        if not dataset_path.exists():
            raise ValueError(
                "Approved administrative asset missing; run scripts.import_admin_units with pinned HDX/NSO inputs"
            )
    opener = gzip.open if dataset_path.suffix == ".gz" else open
    with opener(dataset_path, "rt", encoding="utf-8") as stream:
        return json.load(stream)


def admin_dataset_checksum(data):
    return compute_payload_checksum(data)


def admin_bronze_rows(data):
    provinces, communes = data["provinces"], data.get("communes", [])
    if len(provinces) != 34:
        raise ValueError("DQ-ADM-001: expected exactly 34 provinces")
    codes = {str(p["unit_code"]) for p in provinces}
    all_codes = [str(p["unit_code"]) for p in provinces + communes]
    if len(set(all_codes)) != len(all_codes):
        raise ValueError("Duplicate administrative unit code")
    rows = []
    checksum = admin_dataset_checksum(data)
    for units, level in [(provinces, "PROVINCE_CITY"), (communes, "COMMUNE_WARD_SPECIAL")]:
        for unit in units:
            if level != "PROVINCE_CITY" and unit.get("parent_code") not in codes:
                raise ValueError("DQ-ADM-002: commune references missing parent")
            geometry = unit.get("geometry_geojson")
            if isinstance(geometry, str):
                geometry = json.loads(geometry)
            if geometry and geometry.get("type") not in {"Polygon", "MultiPolygon"}:
                raise ValueError("Administrative geometry must be Polygon or MultiPolygon")
            rows.append(
                {
                    "unit_code": str(unit["unit_code"]),
                    "name": unit["name"],
                    "level_type": level,
                    "sub_type": unit["sub_type"],
                    "parent_code": unit.get("parent_code"),
                    "geometry_geojson": json.dumps(geometry, separators=(",", ":")) if geometry else None,
                    "effective_from": date.fromisoformat(data["effective_from"]),
                    "legacy_aliases": unit.get("legacy_aliases", []),
                    "version": str(data["version"]),
                    "collected_at": datetime.now(timezone.utc).replace(tzinfo=None),
                    "dataset_checksum": checksum,
                }
            )
    return rows


def _canonical_admin_rows(rows):
    # Collection time and the additive fingerprint are absent from legacy snapshots.
    canonical = [{k: v for k, v in row.items() if k not in {"collected_at", "dataset_checksum"}} for row in rows]
    for row in canonical:
        if row.get("geometry_geojson"):
            row["geometry_geojson"] = json.loads(row["geometry_geojson"])
    return sorted(canonical, key=lambda row: row["unit_code"])


@observed_pipeline("dag_admin_units_sync")
def sync_admin_units(db_conn: Any, settings: PipelineSettings, dataset=None, sync_iceberg=True):
    if not sync_iceberg:
        raise ValueError("Administrative publication requires a committed Bronze snapshot")
    data = dataset if dataset is not None else load_admin_units_dataset(settings=settings)
    rows = admin_bronze_rows(data)
    checksum = admin_dataset_checksum(data)
    version, effective = str(data["version"]), date.fromisoformat(data["effective_from"])
    source = enforce_tos_gate(db_conn, SOURCE_NAME)
    inserted, aliases, iceberg_inserted = 0, 0, 0
    source_snapshots = {}
    with source_lock(db_conn, source["id"]):
        with db_conn.cursor() as cur:
            cur.execute(
                "SELECT metadata_json->>'checksum' FROM audit_logs WHERE action='ADMIN_DATASET_PUBLISHED' AND resource_id=%s ORDER BY created_at DESC LIMIT 1",
                (version,),
            )
            previous = cur.fetchone()
            if previous and previous[0] != checksum:
                raise ValueError("Same administrative version has different content")
            cur.execute("SELECT MAX(effective_from) FROM administrative_units WHERE is_current=TRUE")
            latest = cur.fetchone()[0]
            if latest and effective < latest:
                raise ValueError("Administrative release predates current serving version")
            if latest == effective and not previous:
                raise ValueError("Administrative release effective date must advance")
        # A failed Bronze commit must leave every serving row and alias untouched.
        if sync_iceberg:
            catalog = get_iceberg_catalog(settings)
            table_id = "bronze.raw_admin_units_vn"
            table = catalog.load_table(table_id)
            if "dataset_checksum" not in {field.name for field in table.schema().fields}:
                with table.update_schema() as update:
                    update.add_column("dataset_checksum", StringType(), required=False)
            committed = [row for row in read_table_rows(catalog, table_id) if row["version"] == version]
            if committed and (
                any(row.get("dataset_checksum") not in {None, checksum} for row in committed)
                or _canonical_admin_rows(committed) != _canonical_admin_rows(rows)
            ):
                raise ValueError("Same administrative version has different content in committed Bronze")
            iceberg_inserted = append_idempotent(
                catalog,
                table_id,
                rows,
                dedup_key_fields=("unit_code", "version"),
            )
            snapshot = catalog.load_table("bronze.raw_admin_units_vn").current_snapshot()
            if snapshot:
                source_snapshots["bronze.raw_admin_units_vn"] = snapshot.snapshot_id
        try:
            with db_conn.cursor() as cur:
                ids = {}
                for row in rows:
                    code = row["unit_code"]
                    cur.execute(
                        "SELECT id::text, version, name FROM administrative_units WHERE unit_code=%s AND is_current=TRUE",
                        (code,),
                    )
                    current = cur.fetchone()
                    legacy = set(row["legacy_aliases"])
                    if current and current[1] == version:
                        unit_id = current[0]
                    else:
                        if current:
                            legacy.add(current[2])
                            cur.execute(
                                "SELECT alias_name FROM administrative_unit_aliases WHERE administrative_unit_id=%s::uuid",
                                (current[0],),
                            )
                            legacy.update(x[0] for x in cur.fetchall())
                            cur.execute(
                                "UPDATE administrative_units SET is_current=FALSE,effective_to=%s WHERE id=%s::uuid",
                                (effective, current[0]),
                            )
                        unit_id = str(uuid.uuid4())
                        cur.execute(
                            """INSERT INTO administrative_units
                            (id,unit_code,name,normalized_name,level_type,sub_type,parent_id,boundary_geom,version,legal_reference,effective_from,is_current)
                            VALUES (%s::uuid,%s,%s,%s,%s,%s,%s::uuid,
                            CASE WHEN %s::text IS NULL THEN NULL ELSE ST_Multi(ST_GeomFromGeoJSON(%s::text))::geography END,%s,%s,%s,TRUE)""",
                            (
                                unit_id,
                                code,
                                row["name"],
                                normalize_vi_text(row["name"]),
                                row["level_type"],
                                row["sub_type"],
                                ids.get(row["parent_code"]),
                                row["geometry_geojson"],
                                row["geometry_geojson"],
                                version,
                                data["legal_reference"],
                                effective,
                            ),
                        )
                        inserted += 1
                    ids[code] = unit_id
                    legacy.add(row["name"])
                    for alias in sorted(legacy):
                        cur.execute(
                            """INSERT INTO administrative_unit_aliases(administrative_unit_id,alias_name,normalized_alias,alias_type)
                            VALUES (%s::uuid,%s,%s,%s) ON CONFLICT(administrative_unit_id,normalized_alias) DO NOTHING""",
                            (
                                unit_id,
                                alias,
                                normalize_vi_text(alias),
                                "LEGACY_PROVINCE" if row["level_type"] == "PROVINCE_CITY" else "LEGACY_COMMUNE",
                            ),
                        )
                        aliases += cur.rowcount
                cur.execute(
                    "UPDATE administrative_units SET is_current=FALSE,effective_to=%s WHERE is_current=TRUE AND NOT (unit_code=ANY(%s))",
                    (effective, list(ids)),
                )
                if not previous:
                    cur.execute(
                        "INSERT INTO audit_logs(action,resource_type,resource_id,metadata_json) VALUES ('ADMIN_DATASET_PUBLISHED','administrative_dataset',%s,%s::jsonb)",
                        (
                            version,
                            json.dumps(
                                {
                                    "checksum": checksum,
                                    "source": data.get("provenance", {}),
                                    "bronze_written": sync_iceberg,
                                }
                            ),
                        ),
                    )
            db_conn.commit()
        except Exception:
            db_conn.rollback()
            raise
    return {
        "provinces_count": len(data["provinces"]),
        "communes_count": len(data.get("communes", [])),
        "upserted_units": inserted,
        "upserted_aliases": aliases,
        "iceberg_inserted": iceberg_inserted,
        "source_snapshots": source_snapshots,
    }
