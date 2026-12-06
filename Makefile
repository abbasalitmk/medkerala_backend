VENV := $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
MANAGE := $(VENV) manage.py
RUFF := $(if $(wildcard .venv/bin/ruff),.venv/bin/ruff,ruff)
PYTEST := $(if $(wildcard .venv/bin/pytest),.venv/bin/pytest,pytest)

.PHONY: install run worker beat migrate makemigrations seed createsuperuser test lint format check up down logs shell

install:
	uv pip install -r requirements/dev.txt

run:
	$(MANAGE) runserver 0.0.0.0:8000

worker:
	celery -A config worker -l info

beat:
	celery -A config beat -l info --scheduler django_celery_beat.schedulers:DatabaseScheduler

migrate:
	$(MANAGE) migrate

makemigrations:
	$(MANAGE) makemigrations

seed:
	$(MANAGE) loaddata districts
	$(MANAGE) loaddata facilities
	$(MANAGE) loaddata specialties
	$(MANAGE) import_hospitals fixtures/sample_hospitals.csv --verify
	$(MANAGE) loaddata emergency_types || true
	$(MANAGE) loaddata helplines || true

createsuperuser:
	$(MANAGE) createsuperuser

test:
	$(PYTEST) --cov --cov-report=term-missing

lint:
	$(RUFF) check .
	$(RUFF) format --check .

format:
	$(RUFF) check --fix .
	$(RUFF) format .

check:
	$(MANAGE) check

up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f

shell:
	$(MANAGE) shell
