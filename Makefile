.PHONY: validate-s1 up down logs bootstrap test

validate-s1:
	python3 scripts/validate_sprint1.py

up:
	docker compose up -d --build

up-full:
	docker compose --profile orchestration up -d --build

down:
	docker compose --profile orchestration --profile routing down

logs:
	docker compose logs -f --tail=100

bootstrap:
	python3 scripts/bootstrap_infra.py

test:
	pytest -q
