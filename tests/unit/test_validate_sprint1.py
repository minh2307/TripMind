"""Keep baseline validation strict while accepting later project deliverables."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import jsonschema
import pytest

from scripts import validate_sprint1

ROOT = Path(__file__).resolve().parents[2]


def test_sql_validation_accepts_later_migrations(tmp_path, monkeypatch) -> None:
    shutil.copytree(ROOT / "sql", tmp_path / "sql")
    (tmp_path / "sql/postgis/99_additive.sql").write_text(
        "CREATE TABLE later_feature (id INTEGER PRIMARY KEY);", encoding="utf-8"
    )
    monkeypatch.setattr(validate_sprint1, "ROOT", tmp_path)

    assert validate_sprint1.validate_sql_ddls() == 8


@pytest.mark.parametrize(
    "missing_file",
    [
        "01_lakehouse_namespaces_and_tables.sql",
        "02_gold_star_schema.sql",
        "03_operational_postgis_schema.sql",
    ],
)
def test_sql_validation_requires_original_files(tmp_path, monkeypatch, missing_file) -> None:
    shutil.copytree(ROOT / "sql", tmp_path / "sql", ignore=shutil.ignore_patterns(missing_file))
    monkeypatch.setattr(validate_sprint1, "ROOT", tmp_path)

    with pytest.raises(AssertionError, match=missing_file):
        validate_sprint1.validate_sql_ddls()


def test_kafka_validation_accepts_future_schemas(tmp_path, monkeypatch) -> None:
    shutil.copytree(ROOT / "specs/kafka", tmp_path / "specs/kafka")
    (tmp_path / "specs/kafka/future_events.schema.json").write_text(
        json.dumps({"title": "future_events", "type": "object"}), encoding="utf-8"
    )
    monkeypatch.setattr(validate_sprint1, "ROOT", tmp_path)

    validate_sprint1.validate_kafka_schemas()


def test_kafka_validation_checks_additional_schema_validity(tmp_path, monkeypatch) -> None:
    shutil.copytree(ROOT / "specs/kafka", tmp_path / "specs/kafka")
    (tmp_path / "specs/kafka/broken_events.schema.json").write_text(
        json.dumps({"title": "broken_events", "type": 42}), encoding="utf-8"
    )
    monkeypatch.setattr(validate_sprint1, "ROOT", tmp_path)

    with pytest.raises(jsonschema.SchemaError):
        validate_sprint1.validate_kafka_schemas()


def test_kafka_validation_requires_original_schemas(tmp_path, monkeypatch) -> None:
    shutil.copytree(
        ROOT / "specs/kafka",
        tmp_path / "specs/kafka",
        ignore=shutil.ignore_patterns("poi_feedback_events.schema.json"),
    )
    monkeypatch.setattr(validate_sprint1, "ROOT", tmp_path)

    with pytest.raises(AssertionError, match="poi_feedback_events.schema.json"):
        validate_sprint1.validate_kafka_schemas()


def test_kafka_validation_rejects_duplicate_titles(tmp_path, monkeypatch) -> None:
    shutil.copytree(ROOT / "specs/kafka", tmp_path / "specs/kafka")
    (tmp_path / "specs/kafka/zzz_duplicate.schema.json").write_text(
        json.dumps({"title": "poi_feedback_events", "type": "object"}), encoding="utf-8"
    )
    monkeypatch.setattr(validate_sprint1, "ROOT", tmp_path)

    with pytest.raises(AssertionError, match="Duplicate Kafka schema title"):
        validate_sprint1.validate_kafka_schemas()


def test_contract_validation_accepts_unapproved_manual_qa_only_source(tmp_path, monkeypatch):
    import yaml

    shutil.copytree(ROOT / "contracts", tmp_path / "contracts")
    path = tmp_path / "contracts/sources/tourism_portal.contract.yaml"
    contract = yaml.safe_load(path.read_text())
    contract["status"] = "manual_qa_only"
    contract["source"].update({"tos_approved": False, "ingestion_mode": "manual_qa_only"})
    path.write_text(yaml.safe_dump(contract))
    monkeypatch.setattr(validate_sprint1, "ROOT", tmp_path)
    assert validate_sprint1.validate_data_contracts() == 6
    contract["source"]["ingestion_mode"] = "incremental_watermark"
    path.write_text(yaml.safe_dump(contract))
    with pytest.raises(AssertionError, match="tos_approved"):
        validate_sprint1.validate_data_contracts()
