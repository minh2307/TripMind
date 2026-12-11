"""SCD Type 2 Administrative Units Synchronization (34 provinces, 2-tier, Res 202/2025/QH15)."""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from pipelines.tripmind_de.lakehouse import append_idempotent, get_iceberg_catalog
from pipelines.tripmind_de.observability import observed_pipeline
from pipelines.tripmind_de.settings import PipelineSettings
from pipelines.tripmind_de.text_utils import normalize_vi_text


def load_admin_units_dataset(dataset_path: Path | None = None, settings: PipelineSettings | None = None) -> dict[str, Any]:
    if dataset_path is None:
        assert settings is not None
        dataset_path = settings.repo_root / "pipelines" / "data" / "admin_units_vn_2025.json"
    return json.loads(dataset_path.read_text(encoding="utf-8"))


def _bbox_to_geojson(bbox: list[float]) -> str:
    min_lat, max_lat, min_lng, max_lng = bbox
    poly = {
        "type": "MultiPolygon",
        "coordinates": [
            [
                [
                    [min_lng, min_lat],
                    [max_lng, min_lat],
                    [max_lng, max_lat],
                    [min_lng, max_lat],
                    [min_lng, min_lat],
                ]
            ]
        ],
    }
    return json.dumps(poly)


@observed_pipeline("dag_admin_units_sync")
def sync_admin_units(
    db_conn: Any,
    settings: PipelineSettings,
    dataset: dict[str, Any] | None = None,
    sync_iceberg: bool = True,
) -> dict[str, int]:
    """Sync 34 provinces + 2-tier communes + legacy aliases using SCD Type 2 semantics."""
    data = dataset or load_admin_units_dataset(settings=settings)
    version = str(data["version"])
    legal_ref = str(data["legal_reference"])
    effective_from = date.fromisoformat(str(data["effective_from"]))
    provinces = data["provinces"]
    communes = data.get("communes", [])

    if len(provinces) != 34:
        raise ValueError(f"DQ-ADM-001 violation: expected exactly 34 provinces, got {len(provinces)}")

    bronze_rows: list[dict[str, Any]] = []
    now_ts = datetime.now(timezone.utc).replace(tzinfo=None)
    province_id_by_code: dict[str, str] = {}
    upserted_units = 0
    upserted_aliases = 0

    with db_conn.cursor() as cur:
        for prov in provinces:
            unit_code = prov["unit_code"]
            name = prov["name"]
            sub_type = prov["sub_type"]
            norm_name = normalize_vi_text(name)
            geojson_str = _bbox_to_geojson(prov["bbox"]) if "bbox" in prov else None

            cur.execute(
                """
                SELECT id::text, version, name
                FROM administrative_units
                WHERE unit_code = %s AND is_current = TRUE
                """,
                (unit_code,),
            )
            current = cur.fetchone()

            if current and current[1] == version:
                unit_id = current[0]
            else:
                if current:
                    # SCD Type 2: close previous version without breaking historical foreign keys
                    cur.execute(
                        """
                        UPDATE administrative_units
                        SET is_current = FALSE, effective_to = %s
                        WHERE id = %s::uuid
                        """,
                        (effective_from, current[0]),
                    )
                cur.execute(
                    "SELECT id::text FROM administrative_units WHERE unit_code = %s AND version = %s",
                    (unit_code, version),
                )
                existing_ver = cur.fetchone()
                if existing_ver:
                    unit_id = existing_ver[0]
                    cur.execute(
                        "UPDATE administrative_units SET is_current = TRUE, effective_to = NULL WHERE id = %s::uuid",
                        (unit_id,),
                    )
                else:
                    unit_id = str(uuid.uuid4())
                    cur.execute(
                        """
                        INSERT INTO administrative_units (
                            id, unit_code, name, normalized_name, level_type, sub_type,
                            parent_id, boundary_geom, version, legal_reference, effective_from, is_current
                        )
                        VALUES (
                            %s::uuid, %s, %s, %s, 'PROVINCE_CITY', %s,
                            NULL,
                            CASE WHEN %s::text IS NOT NULL THEN ST_GeomFromGeoJSON(%s::text)::geography ELSE NULL END,
                            %s, %s, %s, TRUE
                        )
                        """,
                        (
                            unit_id,
                            unit_code,
                            name,
                            norm_name,
                            sub_type,
                            geojson_str,
                            geojson_str,
                            version,
                            legal_ref,
                            effective_from,
                        ),
                    )
                    upserted_units += 1

            province_id_by_code[unit_code] = unit_id

            for alias in prov.get("legacy_aliases", []):
                cur.execute(
                    """
                    INSERT INTO administrative_unit_aliases (
                        administrative_unit_id, alias_name, normalized_alias, alias_type
                    )
                    VALUES (%s::uuid, %s, %s, 'LEGACY_PROVINCE')
                    ON CONFLICT (administrative_unit_id, normalized_alias) DO NOTHING
                    """,
                    (unit_id, alias, normalize_vi_text(alias)),
                )
                upserted_aliases += cur.rowcount

            bronze_rows.append(
                {
                    "unit_code": unit_code,
                    "name": name,
                    "level_type": "PROVINCE_CITY",
                    "sub_type": sub_type,
                    "parent_code": None,
                    "geometry_geojson": geojson_str,
                    "effective_from": effective_from,
                    "legacy_aliases": prov.get("legacy_aliases", []),
                    "version": version,
                    "collected_at": now_ts,
                }
            )

        for com in communes:
            unit_code = com["unit_code"]
            parent_code = com["parent_code"]
            parent_id = province_id_by_code.get(parent_code)
            if not parent_id:
                raise ValueError(f"DQ-ADM-002 violation: commune {unit_code} references missing parent {parent_code}")

            cur.execute(
                """
                SELECT id::text, version
                FROM administrative_units
                WHERE unit_code = %s AND is_current = TRUE
                """,
                (unit_code,),
            )
            current = cur.fetchone()
            if current and current[1] == version:
                com_id = current[0]
            else:
                if current:
                    cur.execute(
                        "UPDATE administrative_units SET is_current = FALSE, effective_to = %s WHERE id = %s::uuid",
                        (effective_from, current[0]),
                    )
                cur.execute(
                    "SELECT id::text FROM administrative_units WHERE unit_code = %s AND version = %s",
                    (unit_code, version),
                )
                existing_com = cur.fetchone()
                if existing_com:
                    com_id = existing_com[0]
                    cur.execute(
                        "UPDATE administrative_units SET is_current = TRUE, effective_to = NULL WHERE id = %s::uuid",
                        (com_id,),
                    )
                else:
                    com_id = str(uuid.uuid4())
                    cur.execute(
                        """
                        INSERT INTO administrative_units (
                            id, unit_code, name, normalized_name, level_type, sub_type,
                            parent_id, version, legal_reference, effective_from, is_current
                        )
                        VALUES (
                            %s::uuid, %s, %s, %s, 'COMMUNE_WARD_SPECIAL', %s,
                            %s::uuid, %s, %s, %s, TRUE
                        )
                        """,
                        (
                            com_id,
                            unit_code,
                            com["name"],
                            normalize_vi_text(com["name"]),
                            com["sub_type"],
                            parent_id,
                            version,
                            legal_ref,
                            effective_from,
                        ),
                    )
                    upserted_units += 1

            for alias in com.get("legacy_aliases", []):
                cur.execute(
                    """
                    INSERT INTO administrative_unit_aliases (
                        administrative_unit_id, alias_name, normalized_alias, alias_type
                    )
                    VALUES (%s::uuid, %s, %s, 'LEGACY_DISTRICT')
                    ON CONFLICT (administrative_unit_id, normalized_alias) DO NOTHING
                    """,
                    (com_id, alias, normalize_vi_text(alias)),
                )
                upserted_aliases += cur.rowcount

            bronze_rows.append(
                {
                    "unit_code": unit_code,
                    "name": com["name"],
                    "level_type": "COMMUNE_WARD_SPECIAL",
                    "sub_type": com["sub_type"],
                    "parent_code": parent_code,
                    "geometry_geojson": None,
                    "effective_from": effective_from,
                    "legacy_aliases": com.get("legacy_aliases", []),
                    "version": version,
                    "collected_at": now_ts,
                }
            )

        db_conn.commit()

    iceberg_inserted = 0
    if sync_iceberg:
        catalog = get_iceberg_catalog(settings)
        iceberg_inserted = append_idempotent(
            catalog=catalog,
            table_id="bronze.raw_admin_units_vn",
            rows=bronze_rows,
            dedup_key_fields=("unit_code", "version"),
        )

    return {
        "provinces_count": len(provinces),
        "communes_count": len(communes),
        "upserted_units": upserted_units,
        "upserted_aliases": upserted_aliases,
        "iceberg_inserted": iceberg_inserted,
    }
