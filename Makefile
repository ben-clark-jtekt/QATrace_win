SHELL := /bin/bash

COMPOSE := docker compose
UV ?= uv
ENV_FILE := .env
GITLEAKS_IMAGE := ghcr.io/gitleaks/gitleaks:v8.30.1

.PHONY: build up down logs ps shell db-shell migrate makemigrations migrations lint format test check-env hooks-install pre-commit secrets-scan

check-env:
	@test -f $(ENV_FILE) || { \
		echo "error: $(ENV_FILE) not found — run 'cp .env.example .env' and set POSTGRES_PASSWORD"; \
		exit 1; \
	}

build: check-env
	$(COMPOSE) build

up: check-env
	$(COMPOSE) up -d

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f

ps:
	$(COMPOSE) ps

shell: check-env
	$(COMPOSE) exec web sh

db-shell: check-env
	$(COMPOSE) exec db psql -U app_user -d app_db

# Migration helpers run inside the (development) web container — `make up`
# first. Migrations are never applied automatically at container start.
migrate: check-env
	$(COMPOSE) exec web python app/manage.py migrate

makemigrations: check-env
	$(COMPOSE) exec web python app/manage.py makemigrations

# Inspect applied/pending state (`[X]` applied, `[ ]` pending).
migrations: check-env
	$(COMPOSE) exec web python app/manage.py showmigrations

lint:
	$(UV) run --locked ruff check .
	$(UV) run --locked ruff format --check .

format:
	$(UV) run ruff check --fix .
	$(UV) run ruff format .

test:
	$(UV) run --locked pytest

hooks-install:
	$(UV) run --locked pre-commit install

pre-commit:
	$(UV) run --locked pre-commit run --all-files

secrets-scan:
	docker run --rm -v $(CURDIR):/repo -w /repo $(GITLEAKS_IMAGE) dir --redact --verbose .
