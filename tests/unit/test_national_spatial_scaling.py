"""Nationwide processing keeps exact polygon and ordered dedup behavior."""
import json
import random

import pytest

from pipelines.tripmind_de import admin_geometry as admin
from pipelines.tripmind_de import silver_transform_dq as silver
from pipelines.tripmind_de.duckdb_spatial import connect_spatial
from pipelines.tripmind_de.settings import get_pipeline_settings


def polygon(x):
    return json.dumps({'type':'Polygon','coordinates':[[[x,16],[x+1,16],[x+1,17],[x,17],[x,16]]]})


def test_bounds_skip_unrelated_polygons_but_keep_exact_border_ambiguity(monkeypatch):
    try:
        conn=connect_spatial(get_pipeline_settings())
    except RuntimeError as exc:
        if 'extensions could not be loaded' in str(exc):
            pytest.skip('Optional pinned DuckDB extensions are not installed')
        raise
    original=admin.point_in_geometry
    calls=[]
    def counted(*args):
        calls.append(args[3])
        return original(*args)
    monkeypatch.setattr(admin,'point_in_geometry',counted)
    rows=[{'id':str(i),'geometry_geojson':polygon(i)} for i in range(100)]
    assert admin.resolve_admin_geometry(conn,rows,50.5,16.5)['id']=='50'
    assert len(calls)==1
    with pytest.raises(ValueError,match='Ambiguous'):
        admin.resolve_admin_geometry(conn,rows,51,16.5)
    conn.close()


def brute_force(candidates,known):
    clusters=[]
    for item in candidates:
        for group in clusters:
            rep=group[0]
            prior=known.get(silver._source_identity(item))
            if prior and any(known.get(silver._source_identity(c))==prior for c in group):
                group.append(item)
                break
            if rep['province_code']!=item['province_code']:
                continue
            if item['name_is_placeholder'] or any(c['name_is_placeholder'] for c in group):
                continue
            if (silver.haversine_meters(rep['latitude'],rep['longitude'],item['latitude'],item['longitude'])<=150
                    and silver.name_similarity(rep['raw_name'],item['raw_name'])>=0.82):
                group.append(item)
                break
        else:
            clusters.append([item])
    return [[c['source_record_id'] for c in group] for group in clusters]


def test_grid_preserves_first_match_ids_placeholders_and_distance_thresholds():
    rng=random.Random(17)
    candidates=[{'source_name':'OSM','source_record_id':str(i),'raw_name':f'Cafe {i%5}',
        'province_code':str(i%2),'latitude':rng.choice([8.01,16.06,23.49])+rng.random()*0.009,
        'longitude':108.22+rng.random()*0.009,'name_is_placeholder':i%19==0} for i in range(300)]
    known={('OSM',str(i)):f'known-{i%5}' for i in range(0,300,13)}
    expected=brute_force(candidates,known)
    actual=silver._cluster_candidates(candidates,known)
    assert [[c['source_record_id'] for c in group] for group in actual]==expected


def test_far_places_do_not_trigger_quadratic_fuzzy_comparisons(monkeypatch):
    candidates=[{'source_name':'OSM','source_record_id':str(i),'raw_name':f'Cafe {i}',
        'province_code':'01','latitude':10+i*0.01,'longitude':106,
        'name_is_placeholder':False} for i in range(200)]
    def unexpected(*args):
        pytest.fail('Unrelated places must not be compared by fuzzy name')
    monkeypatch.setattr(silver,'name_similarity',unexpected)
    assert len(silver._cluster_candidates(candidates,{}))==200
