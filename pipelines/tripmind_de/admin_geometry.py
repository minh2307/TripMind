"""Exact administrative polygon lookup; missing geometry never falls back to a bbox."""

from __future__ import annotations

import json
from functools import lru_cache

from pipelines.tripmind_de.duckdb_spatial import point_in_geometry


@lru_cache(maxsize=8192)
def _bounds(geometry):
    value = json.loads(geometry)
    if value.get('type') not in {'Polygon', 'MultiPolygon'}:
        return None
    points = []
    def visit(coords):
        if coords and isinstance(coords[0], (int, float)):
            points.append(coords)
        else:
            for child in coords:
                visit(child)
    visit(value['coordinates'])
    if not points:
        return None
    return min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points)


def resolve_admin_geometry(spatial_conn, rows, longitude: float, latitude: float):
    matches = []
    for row in rows:
        geometry = row.get("geometry_geojson") or row.get("boundary_geojson")
        if geometry:
            bounds = _bounds(geometry)
            if bounds and not (bounds[0] <= longitude <= bounds[2] and bounds[1] <= latitude <= bounds[3]):
                continue
        if geometry and point_in_geometry(spatial_conn, longitude, latitude, geometry):
            matches.append(row)
    if len(matches) > 1:
        raise ValueError("Ambiguous administrative boundary: point matches multiple provinces")
    return matches[0] if matches else None
