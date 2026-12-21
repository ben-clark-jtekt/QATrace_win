"""Development settings — used by `make up` (compose web service) and local
manage.py runs. Permissive defaults; never use in production."""

import os

from .base import *  # noqa: F403
from .base import env_bool, env_list

DEBUG = env_bool("DEBUG", True)

# Development falls back to a fixed insecure key so a local .env is not
# required; set SECRET_KEY to override.
SECRET_KEY = os.environ.get("SECRET_KEY") or "django-insecure-dev-only-change-me"

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", ["localhost", "127.0.0.1", "[::1]"])
