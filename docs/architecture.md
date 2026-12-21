# Architecture

## Overview

django-business-app-starter is a reusable Django foundation for internal
business applications. It ships a working Django-on-PostgreSQL stack —
containers, settings, tooling, CI, and documentation — with no domain
models. Build your application on top of it; the infrastructure is meant
to be conventional and boring.

## Repository structure

```
.
├── app/                    # Django project
│   ├── manage.py           # Django CLI (defaults to development settings)
│   ├── config/             # project package: urls, views, wsgi/asgi, settings/
│   ├── gunicorn.conf.py    # production server configuration
│   ├── templates/          # project-level Django templates
│   ├── static/             # project-level static assets
│   └── tests/              # pytest suite
├── docs/                   # Architecture, development, and deployment docs
├── scripts/                # Operational scripts (check_db.py)
├── .github/workflows/      # CI (ruff, gitleaks, pytest, compose, image build)
├── Dockerfile              # Multi-stage application image
├── docker-compose.yml      # Production-shaped base: web + db
├── docker-compose.override.yml  # Development overlay (auto-merged)
├── pyproject.toml          # Project metadata, deps, ruff/pytest config
├── uv.lock                 # Locked dependency graph (committed)
├── Makefile                # Uniform operational commands
├── .env.example            # Documented environment defaults
├── .env                    # Local secrets/config — git-ignored
├── .dockerignore           # Image build-context exclusions
└── .gitignore
```

## Django application structure

The project package is `app/config`. It contains only project
infrastructure — URL routing, the homepage and probe views, WSGI/ASGI
entry points, and the settings package. There are deliberately no domain
apps: the starter demonstrates that the stack works, not a business use
case.

### Settings organization

Split settings under `app/config/settings/`:

| Module                        | Use                                             |
|-------------------------------|-------------------------------------------------|
| `base.py`                     | Shared configuration; not used directly         |
| `development.py`              | Local dev (compose `web`, `manage.py` default)  |
| `production.py`               | Deployed (default for `wsgi.py`/`asgi.py`)      |
| `test.py`                     | pytest via pytest-django                        |

All configuration comes from environment variables — no secrets or hosts
are hardcoded. `base.py` provides `env_bool`/`env_list` parsers; the
environment modules enforce their own requirements (production raises
`ImproperlyConfigured` without a real `SECRET_KEY` and `ALLOWED_HOSTS`).

## Containers

Two services run on an internal Docker bridge network (`internal`).
Nothing outside the network can reach the database; only the web port is
published, and only to `WEB_BIND_ADDRESS` (default `127.0.0.1`).

```
host ──[127.0.0.1:8000]──► web ──[internal network]──► db
```

### web

- Built from `Dockerfile`: `python:3.12-slim`, multi-stage.
  - `builder` stage installs locked dependencies into `/app/.venv` with uv.
  - `runtime` stage copies only the venv + source and runs as UID 10001.
- Working directory `/app`; `./app` and `./scripts` are bind-mounted for
  development so edits on the host are reflected immediately.
- Environment comes from `.env` plus compose-level overrides
  (`POSTGRES_HOST=db`, etc.). No credentials are baked into the image.
- Starts only after `db` reports healthy.
- The image CMD is Gunicorn serving `config.wsgi` (`app/gunicorn.conf.py`).
  `docker-compose.yml` is production-shaped; `docker-compose.override.yml`
  (auto-merged by `docker compose`) adds the dev conveniences — `manage.py
  runserver`, `config.settings.development`, and source bind mounts.
- `collectstatic` runs at image build; WhiteNoise middleware serves the
  baked `STATIC_ROOT` in production while runserver serves finders in dev.
- Exposes `/health/` (liveness — process up) and `/ready/` (readiness —
  `SELECT 1` against PostgreSQL) for load balancers/schedulers.

### db

- `postgres:18-alpine`, initialized with database `app_db` and user
  `app_user`; password comes from `POSTGRES_PASSWORD` in `.env`. Compose
  fails fast if it is unset.
- Data persists in the named volume `db-data` mounted at
  `/var/lib/postgresql` — the layout postgres:18+ expects, which keeps data
  in a major-version subdirectory so future `pg_upgrade` runs work across
  the mount boundary. The volume survives `docker compose down`, restarts,
  and container recreation.
- Health check: `pg_isready -U app_user -d app_db`.
- No host port is published.

## Static files

`collectstatic` runs at image build time, so `STATIC_ROOT` is baked into
the image. WhiteNoise serves it with `CompressedManifestStaticFilesStorage`
— compressed, content-hashed filenames with far-future cache headers. In
development, runserver serves `STATICFILES_DIRS` and app static
directories directly; the manifest lookups fall back to plain paths.

## Security boundaries

- Secrets come from the environment only; `.env` is git-ignored and
  `.env.example` carries placeholders. Gitleaks runs in pre-commit and CI.
- The database is unreachable from the host — internal network only.
- The web container runs as a non-root user (UID 10001).
- Production settings enforce `DEBUG=False`, a real `SECRET_KEY`, explicit
  `ALLOWED_HOSTS`, secure cookies, `SECURE_SSL_REDIRECT` (default on),
  `X_FRAME_OPTIONS=DENY`, `nosniff`, and a `same-origin` referrer policy.
  HSTS and a proxy SSL header are opt-in.
- `/health/` and `/ready/` return only a status string — no configuration,
  connection, or exception details.

## Python dependency management

- `uv` manages dependencies and the `uv.lock` lockfile.
- Runtime deps live under `[project.dependencies]`; dev tooling under
  `[dependency-groups].dev`.
- `uv sync --locked` installs exactly what is locked — used both locally
  and in the Dockerfile (`--locked --no-dev --no-install-project`).
- Python is pinned to `>=3.12,<3.13`, matching the container base image.

## Intended extension points

- **Domain apps**: add Django apps under `app/` for your business logic;
  keep `config/` as project infrastructure.
- **Environment variables**: extend `.env.example` and the settings
  modules together; keep the env-driven convention.
- **Compose services**: add services to `docker-compose.yml` (shared) or
  the override file (dev-only) as needed.
- **CI**: extend `.github/workflows/ci.yml` with project-specific jobs.
- **Templates/static**: `app/templates/` and `app/static/` are the shared
  project-level locations; app-level directories are discovered
  automatically.
