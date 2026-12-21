"""Gunicorn configuration for the production runtime.

Used by the image CMD and the production compose override — the development
environment still runs Django's dev server. Only generic defaults live here;
nothing deployment-specific (hostnames, secrets) is hardcoded.
"""

import os
from pathlib import Path

# The Django project package (config/) sits next to this file; putting that
# directory on sys.path makes `config.wsgi` importable regardless of cwd.
pythonpath = str(Path(__file__).resolve().parent)

# Inside the container the app must accept the published port on all
# interfaces; the host-facing bind is a compose-level concern.
bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"

# Small internal application: a few sync workers is plenty. The classic
# 2*CPU+1 formula is a poor default in containers, so keep it modest and
# tune via GUNICORN_WORKERS.
workers = int(os.environ.get("GUNICORN_WORKERS", "3"))
timeout = int(os.environ.get("GUNICORN_TIMEOUT", "30"))

# Logs to stdout/stderr — visible via `docker compose logs`, matching the
# LOGGING handler convention in settings.
accesslog = "-"
errorlog = "-"

# The gunicornc control socket defaults to $HOME/.gunicorn — the container's
# non-root user has no home, so it fails to bind. Nothing here uses gunicornc
# (signal-based graceful reload is unaffected); disable it rather than leave
# a startup error or a stray socket in /tmp.
control_socket_disable = True
