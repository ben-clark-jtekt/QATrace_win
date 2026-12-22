# Development

QATrace is an internal quality assurance application for laboratory labeling,
print-job management, and traceability. This document describes the current
Django/PostgreSQL development workflow.

## Prerequisites

- Docker Engine with Compose V2 (`docker compose version`)
- `uv` (https://docs.astral.sh/uv/) — manages Python 3.12
- GNU make

## First-time setup

```sh
cp .env.example .env
# edit .env: set POSTGRES_PASSWORD
uv sync          # create .venv with locked deps (incl. dev group)
make build       # build the web image, pull postgres:18-alpine
make up          # start db + web (web waits for db health)
make migrate     # apply Django migrations explicitly
```

Verify:

```sh
make ps                                   # both services up; db healthy
docker compose exec web python scripts/check_db.py
docker compose exec web python app/manage.py check
curl -s http://127.0.0.1:8000/health/     # {"status": "ok"}
curl -s http://127.0.0.1:8000/ready/      # {"status": "ready"}
```

The development app is served by Django's dev server at
`http://127.0.0.1:8000/`. Source under `app/` is live-reloaded through the
Compose bind mount.

## Environment configuration

| Variable | Used by | Default |
|---|---|---|
| `POSTGRES_DB` | db init, web | `app_db` |
| `POSTGRES_USER` | db init, web | `app_user` |
| `POSTGRES_PASSWORD` | db init, web | **required** |
| `WEB_BIND_ADDRESS` | web port bind | `127.0.0.1` |
| `WEB_PORT` | web port bind | `8000` |
| `DJANGO_SETTINGS_MODULE` | web | `config.settings.development` |
| `SECRET_KEY` | web | **required in production**; development has an insecure fallback |
| `ALLOWED_HOSTS` | web | `localhost,127.0.0.1` |
| `DEBUG` | web (development only) | `true` in development settings |

`.env` is git-ignored. Never commit it or real credentials.

## Daily commands

| Command | Action |
|---|---|
| `make build` | Build the web image |
| `make up` | Start the environment detached |
| `make down` | Stop and remove containers; data volume remains |
| `make logs` | Follow service logs |
| `make ps` | Show service status |
| `make shell` | Shell inside the web container |
| `make db-shell` | psql inside `app_db` |
| `make migrate` | Apply pending migrations |
| `make makemigrations` | Create migrations after model changes |
| `make migrations` | Show applied vs pending migrations |
| `make lint` | Ruff check and format check |
| `make format` | Ruff auto-fix and format |
| `make test` | Run pytest in the locked environment |
| `make hooks-install` | Install pre-commit hooks |
| `make pre-commit` | Run all hooks on all files |
| `make secrets-scan` | Gitleaks scan of the working tree |

`make up`, `make build`, `make shell`, and `make db-shell` fail fast if `.env`
is missing.

## Django applications

`app/config` contains project infrastructure: settings, root URLs, health
probes, templates, and WSGI/ASGI entry points.

`app/printing` contains the implemented QATrace domain:

- `Label` — serial number and fixed application metadata snapshot
- `Printer` — configured printer destination matched by exact Windows name
- `PrintJob` — print or reprint request and current lifecycle state
- `PrintEvent` — append-oriented lifecycle history
- `PrintWorker` — registered Windows print-worker identity and hashed token

Use conventional Django application boundaries. Do not put printing domain
models or business behavior in `app/config`.

Management commands run inside the web container because the database is only
reachable on the Compose network:

```sh
docker compose exec web python app/manage.py check
docker compose exec web python app/manage.py migrate
docker compose exec web python app/manage.py createsuperuser
docker compose exec web python app/manage.py shell
```

## Model and migration workflow

The initial labeling/printing schema is documented in
`schemas/qat_trace_drawdb.json`. Preserve referential integrity, uniqueness,
deletion behavior, relationship cardinality, defaults, indexes, and historical
records.

Migrations are explicit and are never applied automatically at container
start.

```sh
make makemigrations        # generate after approved model changes
# Review the generated migration.
make migrate               # apply pending migrations
make migrations            # inspect applied vs pending state
```

For consistency checks:

```sh
docker compose exec web python app/manage.py check
docker compose exec web python app/manage.py makemigrations --check --dry-run
docker compose exec web python app/manage.py migrate --check
```

Review schema-sensitive migrations carefully. When needed, inspect generated
SQL or PostgreSQL constraints directly:

```sh
docker compose exec web python app/manage.py sqlmigrate printing 0001
make db-shell
```

## Testing

Tests run with pytest and pytest-django:

```sh
make test
# or
uv run --locked pytest
```

The pytest settings module is pinned to `config.settings.test` in
`pyproject.toml`. Database access is blocked by default; opt in per test with
`@pytest.mark.django_db`.

pytest-django creates and destroys a throwaway `test_<name>` PostgreSQL
database. Database-backed tests therefore require the configured PostgreSQL
service to be reachable. Inside the Compose environment, run pytest with the
appropriate network and environment settings.

Existing project tests cover the probes and starter views. `app/printing/tests`
covers model creation, validation, duplicate serial numbers, JSON metadata,
relationships, reprint links, status behavior, event history, deletion
behavior, operator print-job workflows, the `createprintworker` command, and
the worker API. The standalone worker suite lives in `worker/tests` with all
Windows APIs mocked.

## Linting, formatting, and security checks

```sh
make lint          # Ruff check + format check
make format        # Ruff auto-fix + format
make pre-commit    # all configured hooks
make secrets-scan  # Gitleaks working-tree scan
```

If untracked local prototype scripts are present, scope application checks to
`app` and `scripts` when necessary rather than modifying unrelated prototypes
as part of another task.

## Application endpoints

| URL | Purpose |
|---|---|
| `/` | Landing page |
| `/health/` | Liveness — `200 {"status": "ok"}` while the process runs |
| `/ready/` | Readiness — `200 {"status": "ready"}` if `SELECT 1` succeeds, otherwise `503` |
| `/admin/` | Django Admin, including printing domain records |
| `/labels/new/` | Guided label data entry with duplicate-serial confirmation |
| `/print-jobs/` | Operator print-job queueing, filtering, detail, cancellation, reprint |
| `/api/printing/worker/` | Authenticated Windows worker claim/event/outcome endpoints |

The distinction between liveness and readiness matters: `/health/` does not
touch PostgreSQL, while `/ready/` gates whether the app can currently serve
traffic.

## Dependencies

```sh
uv add <pkg>              # runtime dependency
uv add --group dev <pkg>  # dev-only dependency
uv lock --upgrade         # refresh uv.lock within declared ranges
```

Commit `uv.lock` after intentional dependency changes. The image build and
locked commands use `--locked` and fail if the lockfile is stale.

## Database persistence

Application data lives in the Compose project's `db-data` named volume.
`make down` removes containers but preserves data. `docker compose down -v`
destroys the volume irreversibly.

PostgreSQL reads `POSTGRES_DB`, `POSTGRES_USER`, and `POSTGRES_PASSWORD` only
when initializing an empty data directory. Changing the password in `.env`
does not change the credential already stored in an existing volume.

## Git workflow

All work happens on feature branches; never commit directly to `main`. CI runs
locked dependency sync, Ruff, Gitleaks, pytest, Compose validation, and an
application image build. Keep local checks green before opening a PR.
