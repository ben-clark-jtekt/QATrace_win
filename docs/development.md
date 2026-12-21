# Development

## Prerequisites

- Docker Engine with Compose V2 (`docker compose version`)
- `uv` (https://docs.astral.sh/uv/) — Python 3.12 is managed by uv; no
  system Python install is required.
- GNU make

## First-time setup

```sh
cp .env.example .env
# edit .env: set POSTGRES_PASSWORD
uv sync          # create .venv with locked deps (incl. dev group)
make build       # build the web image, pull postgres:18-alpine
make up          # start db + web (web waits for db health)
```

Verify:

```sh
make ps                                   # both services up; db healthy
docker compose exec web python scripts/check_db.py
docker compose exec web python app/manage.py migrate   # create Django tables
curl -sI http://127.0.0.1:8000/admin/     # 302 redirect to the admin login
```

## Environment configuration

| Variable                | Used by        | Default                        |
|-------------------------|----------------|--------------------------------|
| `POSTGRES_DB`           | db init, web   | `app_db`                       |
| `POSTGRES_USER`         | db init, web   | `app_user`                     |
| `POSTGRES_PASSWORD`     | db init, web   | **required**                   |
| `WEB_BIND_ADDRESS`      | web port bind  | `127.0.0.1`                    |
| `WEB_PORT`              | web port bind  | `8000`                         |
| `DJANGO_SETTINGS_MODULE`| web            | `config.settings.development`  |
| `SECRET_KEY`            | web            | **required in prod**; dev falls back to an insecure key |
| `ALLOWED_HOSTS`         | web            | `localhost,127.0.0.1`          |
| `DEBUG`                 | web (dev only) | `true` in development settings |

`.env` is git-ignored. Never commit it or real credentials.

## Daily commands

| Command             | Action                                        |
|---------------------|-----------------------------------------------|
| `make build`        | Build the web image                           |
| `make up`           | Start the environment (detached)              |
| `make down`         | Stop and remove containers (data persists)    |
| `make logs`         | Follow service logs                           |
| `make ps`           | Show service status                           |
| `make shell`        | Shell inside the web container                |
| `make db-shell`     | psql inside the db container                  |
| `make migrate`      | Apply pending migrations (dev web container)  |
| `make makemigrations` | Create migrations after model changes       |
| `make migrations`   | Show applied vs pending migrations            |
| `make lint`         | Ruff check + format check (locked env)        |
| `make format`       | Ruff auto-fix + format                        |
| `make test`         | Run pytest in the locked env                  |
| `make hooks-install`| Install the pre-commit git hooks              |
| `make pre-commit`   | Run all pre-commit hooks on all files         |
| `make secrets-scan` | Gitleaks scan of the working tree (Docker)    |

`make up`/`make build`/`make shell`/`make db-shell` fail fast with a clear
message if `.env` is missing.

## Quality gates

Local quality gates run via [pre-commit](https://pre-commit.com) (installed
by `uv sync` as a dev dependency) and
[Gitleaks](https://github.com/gitleaks/gitleaks) for secret scanning.

```sh
make hooks-install    # one-time: install git hooks into .git/hooks
make pre-commit       # run all hooks on all files (what CI expects clean)
make secrets-scan     # gitleaks scan of the working tree
```

Once installed, the hooks run automatically on `git commit`:

- File hygiene: trailing whitespace, end-of-file, YAML/TOML syntax,
  large-file guard (`pre-commit-hooks` v6.0.0).
- Ruff lint (`ruff-check --fix`) and format (`ruff-format`), pinned to the
  locked Ruff version in `uv.lock`.
- Gitleaks on staged changes. The hook runs the gitleaks container image
  (`ghcr.io/gitleaks/gitleaks:v8.30.1`), so it needs the Docker daemon but
  no local gitleaks install. `.gitleaks.toml` extends the default ruleset
  and skips generated files, caches, virtualenvs, and local `.env` files.

`make secrets-scan` scans the working tree (uncommitted files included,
`.env` excluded via `.gitleaks.toml`). To audit committed history instead:

```sh
docker run --rm -v "$PWD:/repo" -w /repo \
  ghcr.io/gitleaks/gitleaks:v8.30.1 git --redact --verbose .
```

To skip hooks for a single commit: `git commit --no-verify` (use sparingly;
CI runs Ruff and Gitleaks independently).

## Django

The project package is `app/config` with split settings:

| Module                        | Use                                            |
|-------------------------------|------------------------------------------------|
| `config.settings.development` | Local dev (compose `web`, `manage.py` default) |
| `config.settings.production`  | Deployed (default for `wsgi.py`/`asgi.py`)     |
| `config.settings.test`        | pytest via pytest-django (see below)           |
| `config.settings.base`        | Shared configuration; not used directly        |

Select a module with `DJANGO_SETTINGS_MODULE` or `--settings`.

Management commands run inside the web container (the database is only
reachable on the internal network — `manage.py` on the host cannot connect):

```sh
docker compose exec web python app/manage.py check
docker compose exec web python app/manage.py migrate
docker compose exec web python app/manage.py createsuperuser
docker compose exec web python app/manage.py shell
```

The app is served by Django's dev server at `http://127.0.0.1:8000/`.
Code edits under `app/` are live-reloaded via the bind mount.

### Testing

Tests run under pytest with pytest-django (`make test` /
`uv run --locked pytest`). The settings module is pinned in
`pyproject.toml` via `--ds=config.settings.test`. Since pytest-django's
precedence is `--ds` > environment variable > ini option, an exported
`DJANGO_SETTINGS_MODULE` cannot hijack the test run — tests are hermetic
and never depend on a developer's `.env` or exported variables.

pytest-django provides the `client` fixture (a `django.test.Client`) and
manages the test-environment lifecycle; `app/tests/conftest.py` exists only
to document the pattern — do not add manual `django.setup()` or
`setup_test_environment()` calls.

Database access is **blocked by default**. To write a database-backed test:

```python
@pytest.mark.django_db
def test_something(): ...
```

pytest-django then creates and destroys a throwaway `test_app_db`
database on the configured PostgreSQL host — the development database is
never touched. Note the db host (`db`) is only reachable inside the compose
network, so `django_db` tests require postgres to be reachable (e.g. run in
the web container's network, or CI with a postgres service / forwarded port
and `POSTGRES_HOST` overridden).

### Application endpoints

| URL         | Purpose                                                        |
|-------------|----------------------------------------------------------------|
| `/`         | Starter homepage (Django template, links to Admin)             |
| `/health/`  | **Liveness** — `200 {"status": "ok"}` while the process runs; never touches PostgreSQL |
| `/ready/`   | **Readiness** — `200 {"status": "ready"}` if `SELECT 1` succeeds, else `503 {"status": "not_ready"}`; no error details exposed |
| `/admin/`   | Django Admin (requires `migrate` + `createsuperuser` to log in)|

The distinction matters operationally: `/health/` answers *"is the
application process responding?"* and stays green even during a database
outage, while `/ready/` answers *"can the application currently serve
traffic?"* — a load balancer should gate traffic on `/ready/` but restart
the container only on `/health/` failures.

Quick checks against the running stack:

```sh
curl -s http://127.0.0.1:8000/health/     # {"status": "ok"}
curl -s http://127.0.0.1:8000/ready/      # {"status": "ready"} or 503
curl -sI http://127.0.0.1:8000/           # 200
curl -sI http://127.0.0.1:8000/admin/     # 302 redirect to the admin login
```

### Database migrations

Migrations are never applied automatically when a container starts — they
are an explicit operational step run inside the web container.

```sh
make up                    # dev stack must be running first
make makemigrations        # create migrations after model changes
make migrations            # inspect status: [X] applied, [ ] pending
make migrate               # apply pending migrations
```

For a preview of exactly what would run before applying:

```sh
docker compose exec web python app/manage.py migrate --plan
```

`manage.py` inside the container picks up the right settings module from
the environment automatically (development or production as configured).

Production-only variables (see `config/settings/production.py` and
[deployment.md](deployment.md)): `SECRET_KEY` (required), `ALLOWED_HOSTS`
(required), `CSRF_TRUSTED_ORIGINS`, `SECURE_SSL_REDIRECT` (default `true`),
`SECURE_HSTS_SECONDS` (opt-in), `SECURE_PROXY_SSL_HEADER` (e.g.
`HTTP_X_FORWARDED_PROTO:https` behind a TLS-terminating proxy).

## Dependencies

```sh
uv add <pkg>              # runtime dependency
uv add --group dev <pkg>  # dev-only dependency
uv lock --upgrade         # refresh uv.lock within declared ranges
```

Commit `uv.lock` — the image build and `make lint`/`make test` use
`--locked` and will fail if the lockfile is stale.

## Database persistence

Data lives in the named volume `django-business-app-starter_db-data`.
`make down` removes containers but not the volume. It is the only copy of
application data; recreating with `-v` or deleting it loses everything.
To wipe the database entirely:

```sh
docker compose down -v     # destroys the volume — irreversible
```

### Credentials and the first-initialisation rule

PostgreSQL only reads `POSTGRES_DB`, `POSTGRES_USER`, and
`POSTGRES_PASSWORD` when the data directory is **empty** — i.e. the first
time a fresh volume starts. On subsequent starts the entrypoint finds an
existing database and ignores those variables entirely. Two consequences:

- **Changing `POSTGRES_PASSWORD` in `.env` does not change the password
  inside an existing database.** The web container will then fail with
  `password authentication failed for user "app_user"` even though the
  configured password is "correct" — the stored credential wins.
- Reusing a volume from an earlier setup carries its original password
  with it, regardless of what `.env` says now.

To fix a mismatched credential **without losing data**, update the stored
password to match `.env` (local socket connections inside the db
container are trusted):

```sh
docker compose exec db psql -U app_user -d app_db \
    -c "ALTER USER app_user WITH PASSWORD '<POSTGRES_PASSWORD from .env>'"
```

To rotate credentials the other way — keep `.env` and reset the
database — destroy and recreate the volume:

```sh
docker compose down -v     # destroys the volume — irreversible
make up
make migrate
```

For a clean database **without** touching the existing volume, run a
parallel stack under a different Compose project name (volumes are
project-scoped, so `<project>_db-data` is fresh):

```sh
WEB_PORT=8001 docker compose -p fresh-check up -d
docker compose -p fresh-check exec web python app/manage.py migrate
```

## Git workflow

- All work happens on feature branches; never commit directly to `main`.
- Use descriptive branch names and commit messages that explain why.
- CI (`.github/workflows/ci.yml`) runs on pushes to `main` and on pull
  requests: `uv sync --locked`, Ruff, Gitleaks, pytest, Compose config
  validation, and a full image build. Keep local changes green against
  `make lint`, `make test`, and `make pre-commit` before opening a PR.

## Stopping and restarting

- `make down` — stop everything; data volume and images remain.
- `make up` — start again; the database picks up where it left off.
- `docker compose up -d --force-recreate web` — recreate only the web
  container (e.g. after env changes).
