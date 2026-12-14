"""A restore publishes one approved release pointer; it must never rewrite table heads."""

from pipelines.tripmind_de import gold_serving_sync as serving
from pipelines.tripmind_de import lakehouse
from pipelines.tripmind_de.gold_release import ReleaseValidationError
import pytest


def test_restore_does_not_partially_rewind_materialized_gold_heads(monkeypatch):
    release = {"release_id": "a" * 64, "gold_snapshots": {"gold.dim_destination": 101, "gold.dim_date": 102}}
    monkeypatch.setattr(serving, "load_release", lambda *args: release)
    published = []
    monkeypatch.setattr(serving, "sync_gold_to_postgis", lambda *args, **kwargs:
        published.append(kwargs["release_id"]) or {"release_id": kwargs["release_id"]})
    def forbidden_write(*args, **kwargs):
        raise AssertionError("restore attempted a non-atomic Gold head rewrite")
    monkeypatch.setattr(lakehouse, "overwrite_table_rows", forbidden_write)
    monkeypatch.setattr(serving, "read_release_table", lambda *args: [])
    result = serving.restore_release(object(), object(), release["release_id"], catalog=object())
    assert result["restored_gold_snapshots"] == {"gold.dim_destination": 101, "gold.dim_date": 102}
    assert published == [release["release_id"]]


def test_scoped_backfill_cannot_replace_national_serving(monkeypatch):
    monkeypatch.setattr(serving, "load_release", lambda *args: {"source_filter": {"source_name": "OSM", "province_code": "48"}})
    class NoSQL:
        def cursor(self):
            raise AssertionError("scoped release reached serving writes")
    with pytest.raises(ReleaseValidationError, match="[Ss]coped"):
        serving.sync_gold_to_postgis(NoSQL(), object(), release_id="a" * 64, catalog=object())
