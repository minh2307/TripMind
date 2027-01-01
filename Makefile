PYTHON ?= python3

.PHONY: validate-s1 up up-full down logs bootstrap lint test test-unit verify migrate migration-status duckdb-extensions ingest-osm airflow-connections sample-data sample-data-remove

validate-s1:
	$(PYTHON) scripts/validate_sprint1.py

up:
	docker compose up -d --build

up-full:
	docker compose --profile orchestration up -d --build

down:
	docker compose --profile orchestration --profile routing down

logs:
	docker compose logs -f --tail=100

bootstrap:
	$(PYTHON) scripts/bootstrap_infra.py

lint:
	$(PYTHON) -m ruff check services/api pipelines scripts tests migrations

test:
	$(PYTHON) -m pytest -q

test-unit:
	$(PYTHON) -m pytest -q tests/unit

verify: lint test-unit validate-s1

migrate:
	$(PYTHON) -m alembic upgrade head

migration-status:
	$(PYTHON) -m alembic current

duckdb-extensions:
	$(PYTHON) -m scripts.install_duckdb_extensions

ingest-osm:
	$(PYTHON) -m scripts.ingest_osm --province-code "$(PROVINCE_CODE)" --bbox "$(BBOX)"

airflow-connections:
	docker compose --profile orchestration exec -w /opt/tripmind airflow python -m scripts.configure_airflow_connections

sample-data:
	$(PYTHON) -m scripts.seed_demo_data

sample-data-remove:
	$(PYTHON) -m scripts.seed_demo_data --remove
