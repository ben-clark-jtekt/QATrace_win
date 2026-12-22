# Deployment

This document describes how to run QATrace in its production-shaped container
configuration and what external infrastructure a real deployment still
requires. It documents the application contract, not a specific hosting
environment.

## Production runtime

The image's default command is Gunicorn serving `config.wsgi` using
`app/gunicorn.conf.py`. `docker-compose.yml` is production-shaped: no command
override, `config.settings.production`, and no source bind mounts.

The development conveniences live in `docker-compose.override.yml`, which
Compose merges automatically during local development. To run the production
configuration, point Compose at the base file alone — an explicit `-f`
disables the automatic override merge:

```sh
# .env must define a real SECRET_KEY and ALLOWED_HOSTS
docker compose -f docker-compose.yml up -d --build
docker compose -f docker-compose.yml exec web \
    python app/manage.py migrate    # migrations are never auto-run
docker compose -f docker-compose.yml down
```

Because the override only adds development conveniences, production mode serves
the code and collected static files baked into the image.

## Application configuration

Environment variables consumed by `config.settings.production`:

| Variable | Required | Purpose |
|---|---|---|
| `SECRET_KEY` | yes | Django secret key; must not be `django-insecure*` |
| `ALLOWED_HOSTS` | yes | Comma-separated hostnames Django may serve |
| `POSTGRES_DB` | no | Database name (default `app_db`) |
| `POSTGRES_USER` | no | Database user (default `app_user`) |
| `POSTGRES_PASSWORD` | yes | Database password |
| `POSTGRES_HOST` | no | Database host (default `db`, the Compose service) |
| `POSTGRES_PORT` | no | Database port (default `5432`) |
| `CSRF_TRUSTED_ORIGINS` | no | Comma-separated origins for CSRF |
| `SECURE_SSL_REDIRECT` | no | Redirect HTTP to HTTPS (default `true`) |
| `SECURE_HSTS_SECONDS` | no | Enable HSTS once TLS is confirmed |
| `SECURE_PROXY_SSL_HEADER` | no | e.g. `HTTP_X_FORWARDED_PROTO:https` |
| `GUNICORN_WORKERS` | no | Worker processes (default `3`) |
| `GUNICORN_TIMEOUT` | no | Worker timeout seconds (default `30`) |
| `PORT` | no | In-container bind port (default `8000`) |

For a plain-HTTP local smoke test of the production configuration, set
`SECURE_SSL_REDIRECT=0` in `.env`. A real deployment should keep TLS behavior
appropriate to its proxy and network boundary.

## Domain data

The current QATrace persistence layer stores labeling and printing records:

- labels and their fixed application metadata snapshots
- configured printers
- print and reprint jobs
- append-oriented print-job lifecycle events

These records are quality/traceability data. Preserve historical events and
referential integrity during deployment, migration, backup, and recovery.
Do not overwrite print history or represent an uncertain physical print outcome
as successful.

## Database migrations

Migrations are explicit operational steps and are never applied at container
start.

Deploying a new application version:

```sh
# 1. Inspect pending migrations against the old app version.
docker compose -f docker-compose.yml \
    exec web python app/manage.py showmigrations

# 2. Rebuild and start the new version.
docker compose -f docker-compose.yml up -d --build

# 3. Review and apply migrations explicitly.
docker compose -f docker-compose.yml \
    exec web python app/manage.py migrate --plan
docker compose -f docker-compose.yml \
    exec web python app/manage.py migrate

# 4. Verify readiness.
curl -s http://127.0.0.1:8000/ready/               # {"status": "ready"}
```

Schema changes affecting existing labels, printers, print jobs, event history,
relationship cardinality, or deletion behavior require explicit design review
before deployment.

## Static files

`collectstatic` runs during image build. WhiteNoise serves compressed,
content-hashed assets from the production image. Rebuild the image after
changes to static assets or application code.

## Health checks

The application exposes two probes for load balancers and schedulers:

- `/health/` — liveness; `200` while the application process runs.
- `/ready/` — readiness; `200` only while PostgreSQL answers `SELECT 1`.

Gate container restarts on `/health/` and inbound traffic on `/ready/`.
Neither endpoint exposes configuration, connection, or error details.

## Data persistence

Application data lives in the Compose project's `db-data` named volume.
Deployments must preserve this volume — it is the only copy of application
data in this configuration. `docker compose down -v` destroys it irreversibly.

A real deployment requires an appropriate PostgreSQL backup and retention
strategy, such as scheduled `pg_dump` or volume snapshots.

## Infrastructure requirements

The application image and Compose files provide the app-level runtime. A real
QATrace deployment still requires environment-specific infrastructure that is
intentionally out of scope:

- TLS termination — a reverse proxy or equivalent, plus appropriate
  `SECURE_PROXY_SSL_HEADER` and `CSRF_TRUSTED_ORIGINS` settings.
- Secret management — inject `SECRET_KEY`, `POSTGRES_PASSWORD`, and other
  secrets from the deployment platform rather than committing `.env`.
- Database backup and retention — required for traceability records.
- Health-check wiring — `/health/` and `/ready/` exist but must be consumed by
  the scheduler, proxy, or monitoring system.
- Monitoring and log shipping — logs currently go to stdout only.
- Print workstation access — physical printing is performed by the standalone
  Windows worker (`worker/`), not the Django container. Windows workstations
  need the printers installed under names matching `printing.Printer.name`,
  SumatraPDF, the worker environment, and HTTPS/HTTP access to QATrace. The
  Django side stores only printer names; it never contacts printers.
