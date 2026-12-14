"""Resolve immutable administrative content to the existing serving SCD2 identities."""
from __future__ import annotations

from typing import Any

from pipelines.tripmind_de.lakehouse import read_table_rows
from pipelines.tripmind_de.text_utils import normalize_vi_text


def pinned_admin_rows(db_conn: Any, catalog: Any, snapshot_id: int) -> list[dict]:
    table = catalog.load_table('bronze.raw_admin_units_vn')
    if type(snapshot_id) is not int or snapshot_id <= 0 or table.snapshot_by_id(snapshot_id) is None:
        raise ValueError('An exact administrative snapshot is required')
    raw = read_table_rows(catalog, 'bronze.raw_admin_units_vn', snapshot_id=snapshot_id)
    if not raw:
        raise ValueError('Pinned administrative snapshot has no approved units')
    with db_conn.cursor() as cur:
        # Only identities come from serving; names, boundaries and dates belong to Bronze.
        cur.execute('SELECT unit_code, version, id::text FROM administrative_units')
        identities = {(code, version): unit_id for code, version, unit_id in cur.fetchall()}
    versions: dict[str, list[dict]] = {}
    release_dates = {}
    for row in raw:
        versions.setdefault(row['unit_code'], []).append(row)
        version, effective = row['version'], row['effective_from']
        if version in release_dates and release_dates[version] != effective:
            raise ValueError('Administrative release has inconsistent effective dates')
        release_dates[version] = effective
    releases = sorted(release_dates, key=lambda version: (release_dates[version], version))
    closes_at = {version: release_dates[releases[index+1]] if index+1 < len(releases) else None
                 for index, version in enumerate(releases)}
    result = []
    for code, history in sorted(versions.items()):
        history.sort(key=lambda row: (row['effective_from'], row['version']))
        for row in history:
            unit_id = identities.get((code, row['version']))
            if not unit_id:
                raise ValueError(f'Pinned administrative version has no serving identity: {code}/{row["version"]}')
            result.append({**row, 'id': unit_id, 'admin_unit_id': unit_id,
                'normalized_name': normalize_vi_text(row['name']), 'legal_reference': None,
                'effective_to': closes_at[row['version']],
                'is_current': row['version'] == releases[-1]})
    return result
