# AGENTS.md

Instructions for anyone (human or agent) working in this repository.

## Purpose

**QATrace** is an internal quality assurance application intended to support
laboratory operations. It is built on the Django foundation imported from
`django-business-app-starter` and is being developed incrementally into a
labeling, print-job, and traceability system.

Current implemented functionality includes:

- Persistent label records for part serial numbers
- Fixed application-defined label metadata snapshots with versioning
- Network printer configuration and activation state
- Print-job and reprint-job records
- Print-worker identity, hashed credentials, and job-claim state
- Append-oriented print-job lifecycle event history
- Guided label data entry with fixed metadata and duplicate confirmation
- Operator print-job queueing, monitoring, cancellation review, and reprints
- Authenticated Windows worker claim, event, and outcome API endpoints
- Standalone Windows print worker (`worker/`) that claims jobs, renders a
  3x4 inch label PDF (serial, line, shift, operator, Eastern timestamp,
  Code 128 barcode, QR code), submits via SumatraPDF to the Windows Print
  Spooler, and reports spooler `JobId`/outcomes
- Django Admin inspection and management for the printing domain
- Django Admin, shared templates, and static assets
- Health (`/health/`) and readiness (`/ready/`) checks
- PostgreSQL persistence through Docker Compose
- pytest, Ruff, pre-commit, Gitleaks, and GitHub Actions quality gates

Planned QATrace capabilities include fuller label-generation workflows and
additional quality laboratory traceability features. Do not imply that planned
capabilities are implemented. In particular, the current implementation does
not yet provide complete label preview, ZPL generation, confirmed physical
print outcomes (`submitted` means spooler acceptance only), a Windows service
wrapper, or broader operator workflows.

The repository is no longer a domain-free starter. It is a QATrace application
built on the original starter's infrastructure and development conventions.

## Approved stack

| Layer             | Decision                             |
|-------------------|--------------------------------------|
| Language          | Python 3.12 (`>=3.12,<3.13`)         |
| Framework         | Django 5.2 LTS                       |
| Database          | PostgreSQL 18 (`postgres:18-alpine`) |
| Dependencies      | uv with committed `uv.lock`          |
| Containers        | Docker Engine + Docker Compose V2    |
| Lint/format       | Ruff (see `pyproject.toml`)          |
| Tests             | pytest + pytest-django               |
| Production server | Gunicorn                             |
| CI                | GitHub Actions                       |
| Security checks   | pre-commit and Gitleaks              |

Do not introduce new frameworks, major dependencies, alternative tooling, new
services, or architectural patterns without explicit approval (see Approval).
Inspect the actual repository before assuming a documented component still
exists or still behaves as described.

## Working principles

1. **Conventional Django architecture.** Prefer conventional Django models,
   forms, views, services, templates, and application boundaries. Avoid
   unnecessary abstraction layers, plugin systems, and speculative
   extensibility. Keep `app/config/` limited to project infrastructure; domain
   functionality belongs in dedicated Django apps.
2. **Domain integrity.** Treat the database schema and its constraints as
   important parts of the application design. Preserve referential integrity,
   uniqueness rules, deletion behavior, relationship cardinality, defaults, and
   historical records. Prefer explicit migrations, and review generated
   migrations before applying or committing them. Do not bypass established
   model relationships with redundant or denormalized relationships without an
   approved design decision.
3. **Historical traceability.** Historical records must remain reliable and
   understandable. Use append-oriented history where appropriate rather than
   silently overwriting prior events. Preserve the distinction between data
   being submitted to an external system and the physical outcome being
   confirmed. Never represent an uncertain external operation as successful.
   Reprints must preserve the relationship to the original label and print
   history rather than pretending to be a new label.
4. **Fixed application metadata.** Label metadata fields are defined and
   interpreted by the application, not by an unrestricted user-defined schema
   engine. Preserve `metadata_version` so historical metadata remains
   interpretable. Do not introduce arbitrary custom-field frameworks or dynamic
   schema builders without explicit approval.
5. **Incremental, task-scoped development.** Implement only what the current
   task specifies. Do not scaffold roadmap features, unused extension points,
   or speculative abstractions. Treat approved design artifacts and recorded
   decisions as authoritative unless the task explicitly requests their
   revision. If requirements conflict with an existing decision, stop and
   report the conflict rather than silently changing direction.
6. **Inspect before changing.** Read relevant code, documentation, migrations,
   configuration, tests, and this file before editing. Follow established
   conventions and identify outdated instructions instead of assuming they are
   accurate.
7. **Validate before claiming done.** Run the checks relevant to the change
   and report actual results — never claim success without running them.
8. **Security and portability.** Never commit credentials, private keys, local
   environment files, database contents, or machine-specific artifacts.
   `.env*` is git-ignored; keep it that way. No passwords in code, images, CI,
   or docs — use `.env.example` for documented placeholders. Avoid hardcoded
   infrastructure addresses, deployment-specific assumptions, and
   environment-specific secrets.
9. **Branches and Git workflow.** All work happens on feature branches. Never
   commit or push directly to `main`. Use descriptive branch names and commit
   messages explaining why.
10. **Approval.** Get explicit approval before introducing new frameworks,
    major dependencies, architectural changes, new services/containers, new
    dynamic metadata systems, or expanding a task's stated scope. Schema
    changes affecting existing data, historical integrity, relationship
    cardinality, or deletion behavior require particular care and explicit
    design review.
11. **Reporting.** On completing a task, report: design decisions and
    assumptions, files created/modified, validation commands run and their
    results, and outstanding issues. Flag ambiguity rather than guessing
    silently.

## Current domain boundary

The `printing` Django app owns the initial QATrace domain model:

| Model       | Responsibility |
|-------------|----------------|
| `Label`     | Persistent label record containing a part serial number and a fixed application metadata snapshot. Serial numbers are strings and are intentionally not unique. |
| `Printer`   | Configured network printing destination with host, port, and activation state. |
| `PrintJob`  | Request to print or reprint a label, including printer selection, copy count, current lifecycle state, timestamps, latest error, and optional reference to an earlier job. |
| `PrintEvent`| Append-oriented lifecycle history for a print job, preserving event type, time, message, and structured context. |
| `PrintWorker`| Registered Windows print-worker identity, hashed token, activation state, and last-seen timestamp used for atomic job claims. |

A label may have many print jobs. Reprinting creates another `PrintJob` linked
to the same `Label`; it must not create another label merely to represent a
reprint. `PrintJob.status` is the current state, while `PrintEvent` records the
timeline used to understand how the job reached that state.

The `printing` app currently provides persistence, validation, constraints,
Django Admin registration, guided label data entry at `/labels/new/`, operator
print-job management at `/print-jobs/`, and authenticated worker endpoints
under `/api/printing/worker/`. A separate Windows PDF worker exists under
`worker/` with its own environment, tests, and README. Real-queue validation
confirmed deterministic spooler matching on local/paused queues; shared
server-forwarded queues can produce `outcome_unknown` when the job leaves the
local `EnumJobs` view. Do not claim physical print confirmation or
exactly-once printing. See `docs/windows-print-worker.md` for validation
status and outstanding verification.

`app/config/` remains project infrastructure: settings, root URLs, landing
page, probes, WSGI/ASGI, and shared configuration. Domain models and business
behavior should not be placed there.

## Repository layout

```
app/
├── manage.py                  # Django CLI (defaults to development settings)
├── config/                    # project package: urls, views, wsgi/asgi
│   └── settings/              # base / development / production / test
├── printing/                  # QATrace printing domain app
│   ├── admin.py               # Admin registration for domain models
│   ├── forms.py               # Guided label data-entry validation
│   ├── migrations/            # Explicit schema migrations
│   ├── models.py              # Label, Printer, PrintJob, PrintEvent
│   ├── templates/             # Label entry and result templates
│   ├── urls.py                # Label workflow routes
│   ├── views.py               # Label creation and duplicate confirmation
│   └── tests/                 # Domain model, form, and workflow tests
├── gunicorn.conf.py           # production server configuration
├── templates/                 # project-level Django templates
├── static/                    # project-level static assets
└── tests/                     # project-level pytest suite
docs/                          # architecture.md, development.md, deployment.md
schemas/                       # approved schema/design artifacts
scripts/                       # operational scripts (check_db.py)
worker/                        # standalone Windows PDF worker (separate env)
Dockerfile                     # multi-stage, non-root, uv-locked; CMD gunicorn
docker-compose.yml             # production-shaped base: web + db, internal net
docker-compose.override.yml    # dev overlay: runserver, dev settings, mounts
Makefile                       # uniform commands (requires `make` installed)
pyproject.toml                 # project metadata, deps, ruff/pytest config
uv.lock                        # locked dependency graph — committed
.pre-commit-config.yaml / .gitleaks.toml   # local quality gates
.github/workflows/ci.yml       # uv sync → ruff → gitleaks → pytest → compose config → image build
.env.example                   # documented placeholders
.env                           # local secrets — git-ignored, never commit
```

Root-level `print_test*.py` files may exist as early local prototypes. They are
not installed Django apps and must not be treated as the source of truth for the
QATrace domain model.

## Validation requirements

Run the checks relevant to the change. When a command requires a running
development stack, start it with `make up` first.

### Python code, models, admin, and tests

```sh
make lint
make test
docker compose exec web python app/manage.py check
```

Equivalent locked commands, when `uv` is available locally:

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
```

If untracked local prototype files are present, scope Ruff to the tracked
application paths when necessary (for example `app` and `scripts`) rather than
allowing unrelated prototypes to obscure application validation.

### Windows worker (worker/)

The worker has its own environment and tests; its Windows APIs are mocked so
the suite runs on Linux/CI:

```sh
cd worker
python -m pip install -e . pytest==8.3.4
pytest
ruff check src tests
```

Worker `work/` artifacts, `worker.toml`, and `*.local.toml` are git-ignored —
never commit credentials, generated PDFs, or probe scripts.

### Model or migration changes

```sh
docker compose exec web python app/manage.py check
docker compose exec web python app/manage.py makemigrations --check --dry-run
docker compose exec web python app/manage.py migrate --check
make test
```

When model changes are intentional:

```sh
make makemigrations
# Review the generated migration before applying it.
make migrate
make migrations
```

Inspect generated SQL or PostgreSQL constraints/indexes when schema fidelity
matters. Migrations affecting existing data, historical integrity, relationship
cardinality, or deletion behavior require explicit design review.

### Repository and infrastructure changes

```sh
make pre-commit       # hook/file-format/security configuration changes
make secrets-scan     # Gitleaks scan of the working tree
docker compose config --quiet
uv lock --check       # after dependency definition changes
```

Validate container health and `scripts/check_db.py` for infrastructure
changes. Check `/health/` and `/ready/` after changes that could affect
runtime behavior.

Never report a validation result unless the corresponding command was actually
executed.

## Environment quick reference

```sh
cp .env.example .env     # set POSTGRES_PASSWORD — required
uv sync                  # create .venv with locked deps (incl. dev group)
make build && make up    # start db + web (web waits on db health)
make ps | make logs      # status / follow logs
make migrate             # apply migrations (explicit — never auto-run)
make db-shell            # psql into the application database (app_db)
docker compose down      # stop; volume persists (-v destroys data)
```

## Documentation

Only the following project documents currently exist:

- `docs/architecture.md` — starter architecture, containers, settings, and
  security boundaries
- `docs/development.md` — development workflow, environment variables,
  testing, and migrations
- `docs/deployment.md` — production runtime and deployment considerations
- `docs/windows-print-worker.md` — Windows PDF print-worker architecture,
  claiming protocol, authentication, and recovery rules
- `schemas/qat_trace_drawdb.json` — approved initial labeling and printing
  schema artifact

Treat repository code and approved schema artifacts as the source of truth when
older prose conflicts with current implementation.
