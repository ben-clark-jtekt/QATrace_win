# AGENTS.md

Instructions for anyone (human or agent) working in this repository.

## Purpose

**django-business-app-starter** — a reusable Django foundation for
developing internal business applications. It provides a working
environment with:

- Django 5.2 project structure and split settings
- PostgreSQL integration
- Docker and Docker Compose configuration
- Environment-based configuration and secrets handling
- Dependency management with uv
- Testing infrastructure (pytest + pytest-django)
- Linting and formatting (Ruff)
- Pre-commit hooks and secret scanning (Gitleaks)
- GitHub Actions CI
- Makefile development commands
- Shared templates and static assets
- Development and deployment documentation
- Health (`/health/`) and readiness (`/ready/`) checks
- Production runtime (Gunicorn + WhiteNoise)

The starter intentionally contains no domain models or business logic —
it demonstrates that the stack works, not a business use case. Keep it
small, conventional, secure, and easy to understand.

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

Do not introduce new frameworks, major dependencies, or alternative tooling
without explicit approval (see Approval). Do not assume every listed
component is implemented — inspect the actual repository before making
claims about its current state.

## Working principles

1. **Conventional Django.** Prefer standard Django patterns and
   configuration over custom abstractions. A developer familiar with
   Django should find no surprises here.
2. **Keep the foundation small.** This is a starter, not a framework. Do
   not build plugin architectures, abstraction layers, or speculative
   extensibility mechanisms. Domain functionality belongs in dedicated
   Django apps added by projects built on the starter; `app/config/` is
   project infrastructure, not a home for business logic.
3. **Incremental, task-scoped work.** Implement only what the current task
   specifies. Do not build ahead, scaffold unused features, or expand scope
   on your own initiative. Stop at task boundaries and report.
4. **Inspect before changing.** Read existing code, documentation, and
   configuration (`README.md`, `docs/`, `pyproject.toml`, `Dockerfile`,
   `docker-compose.yml`, this file) before making changes. Follow
   established conventions, and identify outdated instructions rather than
   assuming they remain accurate.
5. **Validate before claiming done.** Run the checks relevant to your
   change and report actual results — never claim success without running
   them:
   - `make lint` / `uv run --locked ruff check .` and `ruff format --check .`
   - `make test` / `uv run --locked pytest`
   - `make pre-commit` / `make secrets-scan` for hook and secret-scan changes
   - `docker compose config --quiet` after touching Compose files
   - `uv lock --check` after touching `pyproject.toml`
   - Container health + `scripts/check_db.py` for infra changes
6. **Security and portability.** Never commit credentials, private keys,
   local environment files, database contents, or machine-specific
   artifacts. `.env*` is git-ignored; keep it that way. No passwords in
   code, images, CI, or docs — use `.env.example` for documented
   placeholders. Avoid hardcoded infrastructure addresses,
   deployment-specific assumptions, and environment-specific secrets.
7. **Branches and Git workflow.** All work happens on feature branches.
   Never commit or push directly to `main`. Use descriptive branch names
   and descriptive commit messages explaining why.
8. **Approval.** Get explicit approval before introducing new frameworks,
   major dependencies, architectural changes, new services/containers, or
   expanding a task's stated scope. When in doubt, ask.
9. **Reporting.** On completing a task, report: design decisions and
   assumptions, files created/modified, validation commands run and their
   results, and outstanding issues. Flag anything ambiguous rather than
   guessing silently.

## Repository layout

```
app/
├── manage.py                  # Django CLI (defaults to development settings)
├── config/                    # project package: urls, views, wsgi/asgi
│   └── settings/              # base / development / production / test
├── gunicorn.conf.py           # production server configuration
├── templates/                 # project-level Django templates
├── static/                    # project-level static assets
└── tests/                     # pytest suite (config.settings.test)
docs/                          # architecture.md, development.md, deployment.md
scripts/                       # operational scripts (check_db.py)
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
