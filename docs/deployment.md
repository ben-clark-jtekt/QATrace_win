# Deployment

This document describes how to run the application in its production
configuration and what external infrastructure a real deployment still
requires. It is intentionally generic — it documents the application's
contract, not a specific hosting environment.

## Production runtime

The image's default command is Gunicorn serving `config.wsgi`
(configuration in `app/gunicorn.conf.py`). `docker-compose.yml` is
production-shaped: no command override, `config.settings.production`,
no bind mounts. The dev conveniences live in
`docker-compose.override.yml`, which Compose merges automatically.

To run the production configuration, point Compose at the base file
alone — an explicit `-f` disables the automatic override merge:

```sh
# .env must define a real SECRET_KEY and ALLOWED_HOSTS
docker compose -f docker-compose.yml up -d --build
docker compose -f docker-compose.yml exec web \
    python app/manage.py migrate    # migrations are never auto-run
docker compose -f docker-compose.yml down
```

Because overrides only ever *add* development conveniences, the container
in production mode serves exactly what was baked into the image (code +
collected static files).

## Application configuration

Environment variables consumed by `config.settings.production`:

| Variable                  | Required | Purpose                                          |
|---------------------------|----------|--------------------------------------------------|
| `SECRET_KEY`              | yes      | Django secret key; must not be `django-insecure*` |
| `ALLOWED_HOSTS`           | yes      | Comma-separated hostnames Django may serve        |
| `POSTGRES_DB`             | no       | Database name (default `app_db`)                  |
| `POSTGRES_USER`           | no       | Database user (default `app_user`)                |
| `POSTGRES_PASSWORD`       | yes      | Database password                                 |
| `POSTGRES_HOST`           | no       | Database host (default `db`, the compose service) |
| `POSTGRES_PORT`           | no       | Database port (default `5432`)                    |
| `CSRF_TRUSTED_ORIGINS`    | no       | Comma-separated origins for CSRF (HTTPS hosts)    |
| `SECURE_SSL_REDIRECT`     | no       | Redirect HTTP→HTTPS (default `true`)              |
| `SECURE_HSTS_SECONDS`     | no       | Enable HSTS once TLS is confirmed (default `0`)   |
| `SECURE_PROXY_SSL_HEADER` | no       | e.g. `HTTP_X_FORWARDED_PROTO:https` behind a TLS-terminating proxy |
| `GUNICORN_WORKERS`        | no       | Worker processes (default `3`)                    |
| `GUNICORN_TIMEOUT`        | no       | Worker timeout seconds (default `30`)             |
| `PORT`                    | no       | In-container bind port (default `8000`)           |

For a plain-HTTP local smoke test of the production configuration, set
`SECURE_SSL_REDIRECT=0` in `.env` — production keeps the secure default
otherwise.

## Database migrations

Migrations are an explicit operational step, never applied at container
start. Deploying a new application version:

```sh
# 1. run against the OLD app version — inspect what is pending
docker compose -f docker-compose.yml \
    exec web python app/manage.py showmigrations

# 2. rebuild and start the NEW version
docker compose -f docker-compose.yml up -d --build

# 3. apply migrations explicitly, then let traffic in
docker compose -f docker-compose.yml \
    exec web python app/manage.py migrate --plan   # review first
docker compose -f docker-compose.yml \
    exec web python app/manage.py migrate

# 4. verify
curl -s http://127.0.0.1:8000/ready/               # {"status": "ready"}
```

## Static files

`collectstatic` runs at image build time (`Dockerfile`), so `STATIC_ROOT`
is baked in and WhiteNoise serves it with content-hashed, compressed,
far-future-cache URLs. To rebuild assets: `docker compose build`.

## Health checks

The application exposes two probes for load balancers and schedulers:

- `/health/` — liveness; `200` while the process runs. Gate container
  restarts on this.
- `/ready/` — readiness; `200` only while PostgreSQL answers `SELECT 1`.
  Gate inbound traffic on this.

Neither endpoint exposes configuration, connection, or error details.

## Data persistence

Application data lives in the `db-data` named volume. **Deployments must
preserve this volume** — it is the only copy of application data;
`docker compose down -v` destroys it irreversibly. Arrange
backup/retention appropriate to your environment (e.g. scheduled
`pg_dump`, volume snapshots).

## Infrastructure requirements

The application container and Compose files provide everything the app
itself needs. A real deployment still requires infrastructure that is
intentionally out of scope for this starter:

- **TLS termination** — either a reverse proxy in front (set
  `SECURE_PROXY_SSL_HEADER`) or disabling the SSL redirect; Gunicorn is
  currently published directly and speaks plain HTTP.
- **Secret management** — `.env`/`env_file` is a local convention, not a
  secrets store. Inject `SECRET_KEY`, `POSTGRES_PASSWORD`, and other
  secrets from your platform's secret manager.
- **Backup/retention** — for the `db-data` volume (see above).
- **Container health wiring** — `/health/` and `/ready/` exist but nothing
  consumes them yet (compose `healthcheck:` or a scheduler).
- **Monitoring/log shipping** — none configured; logs go to stdout only.
