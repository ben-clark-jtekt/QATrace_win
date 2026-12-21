# Architecture

## Overview

QATrace is an internal quality assurance application for laboratory labeling,
print-job management, and historical traceability. It is built on the imported
Django/PostgreSQL foundation from `django-business-app-starter` and is being
developed incrementally.

The current implementation establishes the labeling and printing persistence
layer. It provides domain models, database constraints, migrations, Django
Admin registration, and tests. It does not yet implement complete label
preview, ZPL generation, physical printer communication, or end-to-end
operator workflows.

## Repository structure

```text
.
├── app/                         # Django project
│   ├── manage.py                # Django CLI; development settings by default
│   ├── config/                  # project package: URLs, probes, settings, WSGI/ASGI
│   ├── printing/                # QATrace labeling and printing domain app
│   ├── templates/               # project-level Django templates
│   ├── static/                  # project-level static assets
│   └── tests/                   # project-level pytest suite
├── docs/                        # architecture, development, deployment docs
├── schemas/                     # approved design/schema artifacts
├── scripts/                     # operational scripts (check_db.py)
├── Dockerfile                   # multi-stage production image
├── docker-compose.yml           # production-shaped web + db services
├── docker-compose.override.yml  # development overlay
├── Makefile                     # uniform operational commands
├── pyproject.toml               # dependencies and tool configuration
└── uv.lock                      # committed locked dependency graph
```

Root-level `print_test*.py` files may exist as earlier local prototypes. They
are not installed Django applications and are not part of the implemented
`printing` domain.

## Django structure

The project package is `app/config`. It contains project infrastructure:
settings, root URL routing, the starter landing page, health/readiness probes,
and WSGI/ASGI entry points. Domain behavior belongs in dedicated Django apps.

The installed domain app is `app/printing`. It owns the initial QATrace schema:

| Model | Responsibility |
|---|---|
| `Label` | Persistent label record containing a part serial number, fixed application metadata snapshot, metadata version, creation timestamp, and optional creator. Serial numbers are intentionally not unique. |
| `Printer` | Configured network printing destination with a unique name, host, port, activation state, and creation timestamp. |
| `PrintJob` | Request to print or reprint a label, including label, printer, status, copies, requester, lifecycle timestamps, latest error, and optional `reprint_of` reference. |
| `PrintEvent` | Append-oriented lifecycle history for a print job, including event type, timestamp, message, and structured JSON details. |

A label can have multiple print jobs. A reprint is another `PrintJob` pointing
to the same `Label` and optionally to the earlier `PrintJob`; it does not
create another label merely to represent the reprint.

`PrintJob.status` records the current lifecycle state. `PrintEvent` preserves
the event history that explains how the job reached that state. Status values
and event types are represented with Django `TextChoices`.

## Schema and integrity

The initial physical schema is defined by
`schemas/qat_trace_drawdb.json` and implemented in `app/printing/models.py`
plus migrations.

Important integrity properties include:

- `labels.serial_number` is indexed but deliberately not unique.
- `labels.metadata` and `print_events.details` use PostgreSQL JSONB.
- Positive-value checks protect `metadata_version` and `copies`.
- `printers.port` is constrained to `1..65535`.
- `print_jobs.status` is constrained to the approved lifecycle values.
- Label, printer, and event relationships use restrictive deletion behavior.
- Reprint and user references are preserved as nullable and use `SET NULL` at
  the database level where implemented.
- Approved composite indexes cover job status/time and event job/time lookups.

Treat schema constraints as part of the domain design. Changes to deletion
behavior, uniqueness, relationship cardinality, or historical data require
explicit review and explicit migrations.

## Metadata model

Label metadata is a fixed application-defined snapshot stored as JSONB. It is
not a dynamic user-defined form or schema engine. `metadata_version` records
which application metadata structure was used so historical labels remain
interpretable.

Do not add arbitrary custom-field frameworks or dynamic schema builders
without explicit approval.

## Settings organization

Settings are split under `app/config/settings/`:

| Module | Use |
|---|---|
| `base.py` | Shared configuration; includes installed apps |
| `development.py` | Local development and Compose `web` service |
| `production.py` | Deployed runtime; strict security requirements |
| `test.py` | pytest via pytest-django |

Configuration comes from environment variables. Production requires a real
`SECRET_KEY` and explicit `ALLOWED_HOSTS`. Development provides a local
insecure fallback key only for convenience.

## Containers

Two services run on an internal Docker bridge network:

```text
host ──[127.0.0.1:8000]──► web ──[internal network]──► db
```

### web

- Built from `Dockerfile` on `python:3.12-slim`.
- Builder stage installs locked dependencies with uv.
- Runtime runs as non-root UID 10001.
- Production command is Gunicorn serving `config.wsgi`.
- Development overlay runs `manage.py runserver` and bind-mounts `app/` and
  `scripts/`.
- Exposes `/health/` for liveness and `/ready/` for PostgreSQL readiness.

### db

- `postgres:18-alpine`.
- Database `app_db`, user `app_user`, password from `.env`.
- Persistent data in the `db-data` named volume.
- No database port is published to the host.

The Compose project and image names currently remain
`django-business-app-starter*`. They are runtime identifiers inherited from the
foundation; changing them belongs in a dedicated infrastructure task.

## Static files

`collectstatic` runs during image build. WhiteNoise serves compressed,
content-hashed files from the production image. In development, the Django dev
server serves project and app static assets directly.

## Security boundaries

- Secrets come from environment configuration; `.env` is git-ignored.
- PostgreSQL is reachable only on the internal Compose network.
- The application container runs as a non-root user.
- Production settings enforce `DEBUG=False`, secure cookies, HTTPS redirect by
  default, denied framing, `nosniff`, and a same-origin referrer policy.
- `/health/` and `/ready/` return only status strings, not configuration or
  error details.
- Gitleaks and pre-commit checks protect credentials and repository hygiene.

## Intended extension points

- Add future QATrace functionality in dedicated Django apps or inside
  `printing` when it is clearly part of the same domain boundary.
- Extend the printing workflow with explicit models, services, forms, views,
  and migrations as approved — not speculative framework layers.
- Extend `.env.example` and settings together for new environment
  configuration.
- Add Compose services only with explicit approval.
- Extend CI and quality gates without weakening existing checks.
