# QATrace_win
QATrace is an integrated application designed to support quality laboratory operations through centralized label generation, print-job management, and historical traceability data management.

## Starter foundation

This project is based on `ben-clark-jtekt/django-business-app-starter`.
The Django foundation has been imported; QATrace-specific business functionality
has not yet been implemented. Existing root-level `print_test*.py` scripts are
preserved as prototypes and are not integrated into the Django application.

## What's included

- Django 5.2 project with split settings (development / production / test)
- PostgreSQL 18 with a persistent volume and health checks
- Docker multi-stage image running Gunicorn as a non-root user
- Docker Compose development environment (auto-merged dev overlay)
- Environment-based configuration via `.env`
- Django Admin, shared templates, and static assets (WhiteNoise)
- Liveness (`/health/`) and readiness (`/ready/`) endpoints
- pytest + pytest-django test suite
- Ruff linting and formatting
- pre-commit hooks and Gitleaks secret scanning
- GitHub Actions CI (lint → secret scan → tests → image build)
- Makefile with standard development commands
- uv dependency management with a committed `uv.lock`

## Stack

Python 3.12 · Django 5.2 LTS · PostgreSQL 18 · Docker Compose V2 ·
Gunicorn · uv · Ruff · pytest

## Prerequisites

- Docker Engine with Compose V2 (`docker compose version`)
- `uv` (https://docs.astral.sh/uv/) — manages Python 3.12; no system
  Python install required
- GNU make

## Initial setup

```sh
cp .env.example .env
# edit .env: set POSTGRES_PASSWORD
uv sync            # locked deps incl. dev group
make build         # build the web image, pull postgres:18-alpine
make up            # start db + web (web waits for db health)
make migrate       # create the Django tables
```

Verify:

```sh
make ps                                   # both services up; db healthy
docker compose exec web python scripts/check_db.py
curl -s http://127.0.0.1:8000/health/     # {"status": "ok"}
curl -s http://127.0.0.1:8000/ready/      # {"status": "ready"}
```

## Environment configuration

`.env` holds local configuration and secrets; it is git-ignored. See
`.env.example` and [docs/development.md](docs/development.md) for the full
variable list. `POSTGRES_PASSWORD` is required; everything else has safe
development defaults.

## Starting and stopping

```sh
make up        # start (detached)
make down      # stop; the database volume persists
make logs      # follow logs
make ps        # service status
```

## Django Admin

Admin lives at `/admin/`. Create a login after migrating:

```sh
docker compose exec web python app/manage.py createsuperuser
```

## Tests and linting

```sh
make test          # pytest in the locked environment
make lint          # ruff check + format check
make pre-commit    # all pre-commit hooks on all files
make secrets-scan  # Gitleaks scan of the working tree
```

## Database migrations

Migrations are explicit — never auto-applied at container start:

```sh
make makemigrations   # after model changes
make migrations       # show applied vs pending
make migrate          # apply pending migrations
```

## Development vs production

`docker-compose.yml` is production-shaped (Gunicorn +
`config.settings.production`). `docker-compose.override.yml` merges in
development conveniences automatically — `runserver`, development
settings, and source bind mounts — so `make up` gives you a dev
environment. See [docs/deployment.md](docs/deployment.md) for running the
production configuration and what a real deployment still needs.

The imported package name, Compose project/image names, and starter branding
are unchanged for now. Specialize these before running alongside the source
starter to avoid sharing its Compose project resources.

## Documentation

- [docs/architecture.md](docs/architecture.md) — structure, containers,
  settings, and security boundaries
- [docs/development.md](docs/development.md) — daily workflow, env vars,
  testing, and migrations
- [docs/deployment.md](docs/deployment.md) — production runtime and
  deployment checklist
