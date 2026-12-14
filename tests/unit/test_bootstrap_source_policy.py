"""Bootstrap fixtures must not bypass the registry's manual-only source decision."""

from scripts import bootstrap_infra as bootstrap


def test_bootstrap_seed_excludes_unapproved_manual_sources(monkeypatch):
    submitted = []
    monkeypatch.setattr(bootstrap, "load_source_contracts", lambda _: {
        "APPROVED": {"source": {"tos_approved": True, "ingestion_mode": "batch"}},
        "MANUAL": {"source": {"tos_approved": False, "ingestion_mode": "manual_qa_only"}},
    })
    monkeypatch.setattr(bootstrap, "ingest_bronze_batch", lambda conn, settings, source, rows, replay:
        submitted.append((source, rows)) or {"records_inserted_iceberg": len(rows)})
    result = bootstrap.ingest_approved_seed_records(None, None, [
        {"source_name": "APPROVED", "source_record_id": "a"},
        {"source_name": "MANUAL", "source_record_id": "b"},
        {"source_name": "UNKNOWN", "source_record_id": "c"},
    ])
    assert submitted == [("APPROVED", [{"source_name": "APPROVED", "source_record_id": "a"}])]
    assert result["skipped_unapproved"] == 2
