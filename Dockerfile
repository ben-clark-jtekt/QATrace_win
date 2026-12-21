# syntax=docker/dockerfile:1

# ---------------------------------------------------------------------------
# builder: resolve and install locked dependencies into a virtualenv
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /uvx /usr/local/bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev --no-install-project

# ---------------------------------------------------------------------------
# runtime: slim image with only the virtualenv and source
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    VIRTUAL_ENV=/app/.venv \
    PATH="/app/.venv/bin:$PATH"

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

WORKDIR /app

COPY --from=builder /app/.venv ./.venv
COPY app/ ./app/
COPY scripts/ ./scripts/

# Bake static files into the image: production WhiteNoise serves STATIC_ROOT.
# Throwaway SECRET_KEY/ALLOWED_HOSTS only satisfy production
# settings validation during collectstatic — they are RUN-scoped, never in
# the image environment or the running container.
RUN DJANGO_SETTINGS_MODULE=config.settings.production \
    SECRET_KEY=collectstatic-build-only \
    ALLOWED_HOSTS=localhost \
    python app/manage.py collectstatic --noinput

USER app

EXPOSE 8000

# Production runtime: gunicorn serving config.wsgi (development compose
# overrides this with `manage.py runserver`).
CMD ["gunicorn", "--config", "app/gunicorn.conf.py", "config.wsgi:application"]
