# QATrace

QATrace is an internal quality assurance application for laboratory labeling
and printing. It is built on the imported `django-business-app-starter`
foundation and is being developed incrementally.

The current implementation provides the initial labeling and printing domain:

- `Label` — persistent part serial number and fixed application metadata
- `Printer` — configured network printing destination and activation state
- `PrintJob` — print or reprint request with lifecycle state and copy count
- `PrintEvent` — append-oriented history for print-job lifecycle events
- `PrintWorker` — registered Windows print-worker identity and hashed token
- Guided label data entry at `/labels/new/`, including fixed metadata capture
  and confirmation before creating a duplicate serial number
- Print-job queueing and monitoring at `/print-jobs/`, plus authenticated
  Windows-worker claim, event, and outcome endpoints

Django Admin registration, PostgreSQL constraints, migrations, and tests are
implemented for these entities. A standalone Windows PDF worker under
`worker/` claims jobs, renders a 3x4 inch traceability label (serial,
line, shift, operator, Eastern timestamp, Code 128 barcode, and QR code), and
submits it through SumatraPDF to the Windows Print Spooler. Real-queue
validation has confirmed deterministic document matching on local queues;
shared print-server queues can report `outcome_unknown` when the job leaves
the local view too quickly. See
[docs/windows-print-worker.md](docs/windows-print-worker.md).

Root-level `print_test*.py` files are earlier local prototypes. They are not
installed Django apps or part of the implemented printing domain.

## Stack

Python 3.12 · Django 5.2 LTS · PostgreSQL 18 · Docker Compose V2 ·
Gunicorn · uv · Ruff · pytest

## Prerequisites

- Docker Engine with Compose V2 (`docker compose version`)
- `uv` (https://docs.astral.sh/uv/) — manages Python 3.12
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
variable list. `POSTGRES_PASSWORD` is required; other values have safe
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

The printing app's label, printer, print-job, and print-event records are
registered for inspection and management.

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

Review generated migrations before applying them. Schema changes affecting
historical records, referential integrity, or deletion behavior require
particular care.

## Development vs production

`docker-compose.yml` is production-shaped (Gunicorn +
`config.settings.production`). `docker-compose.override.yml` merges in
development conveniences automatically — `runserver`, development settings,
and source bind mounts — so `make up` gives you a development environment.
See [docs/deployment.md](docs/deployment.md) for the production configuration.

The Compose project and image names still use `django-business-app-starter`
because they are runtime identifiers imported with the foundation. Rename them
in a dedicated infrastructure change if they will conflict with a parallel
starter deployment.

## Documentation

- [docs/architecture.md](docs/architecture.md) — QATrace structure, domain
  boundary, containers, settings, and security boundaries
- [docs/development.md](docs/development.md) — daily workflow, environment
  variables, testing, and migrations
- [docs/deployment.md](docs/deployment.md) — production runtime and deployment
  considerations
- [docs/windows-print-worker.md](docs/windows-print-worker.md) — Windows print
  worker architecture, API contract, and validation status
- [worker/README.md](worker/README.md) — Windows worker setup, configuration,
  startup, and printer onboarding
- [schemas/qat_trace_drawdb.json](schemas/qat_trace_drawdb.json) — approved
  initial labeling and printing schema
