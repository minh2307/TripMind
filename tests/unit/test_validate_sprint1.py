"""Keep baseline validation strict while accepting later project deliverables."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import jsonschema
import pytest
import yaml

from app.main import create_app
from scripts import validate_sprint1

ROOT = Path(__file__).resolve().parents[2]


def test_openapi_contract_covers_all_runtime_paths():
    assert validate_sprint1.validate_openapi() == len(create_app().openapi()["paths"])


def test_openapi_gate_normalizes_equivalent_path_parameter_names(tmp_path, monkeypatch):
    path = tmp_path / "specs/openapi/gold-data-api.v1.yaml"
    path.parent.mkdir(parents=True)
    payload = yaml.safe_load((ROOT / "specs/openapi/gold-data-api.v1.yaml").read_text(encoding="utf-8"))
    methods = payload["paths"].pop("/api/v1/demo/shared-trips/{shareToken}")
    methods["get"]["parameters"][0]["name"] = "token"
    payload["paths"]["/api/v1/demo/shared-trips/{token}"] = methods
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    monkeypatch.setattr(validate_sprint1, "ROOT", tmp_path)
    assert validate_sprint1.validate_openapi() == len(create_app().openapi()["paths"])


@pytest.mark.parametrize("drift", ["method", "parameter", "enum", "security", "problem"])
def test_openapi_gate_rejects_runtime_drift(tmp_path, monkeypatch, drift):
    src = ROOT / "specs/openapi/gold-data-api.v1.yaml"
    payload = yaml.safe_load(src.read_text(encoding="utf-8"))
    target = tmp_path / "specs/openapi/gold-data-api.v1.yaml"
    target.parent.mkdir(parents=True)
    if drift == "method":
        payload["paths"]["/api/v1/destinations"].pop("get")
    elif drift == "parameter":
        near = payload["paths"]["/api/v1/destinations/nearby"]["get"]
        near["parameters"] = [parameter for parameter in near["parameters"] if parameter["name"] != "lat"]
    elif drift == "enum":
        key = payload["paths"]["/api/v1/b2b/api-keys"]["post"]["requestBody"]["content"]["application/json"]["schema"]
        if "$ref" in key:
            key = payload["components"]["schemas"][key["$ref"].split("/")[-1]]
        key["properties"]["tier"]["enum"] = ["WRONG"]
    elif drift == "security":
        payload["paths"]["/api/v1/b2b/api-keys"]["get"]["security"] = []
    else:
        payload["paths"]["/api/v1/demo/shared-trips/{shareToken}"]["get"]["responses"].pop("410")
    target.write_text(yaml.safe_dump(payload), encoding="utf-8")
    monkeypatch.setattr(validate_sprint1, "ROOT", tmp_path)
    with pytest.raises(AssertionError, match="OpenAPI drift"):
        validate_sprint1.validate_openapi()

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
