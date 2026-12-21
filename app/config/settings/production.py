"""Production settings — strict, environment-driven configuration.

Requires SECRET_KEY and ALLOWED_HOSTS. Security settings apply
safe defaults without assuming a hostname or deployment architecture; TLS and
proxy behaviour are opt-in via environment variables (see docs/development.md).
"""

import os

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import env_bool, env_list

DEBUG = False

_secret_key = os.environ.get("SECRET_KEY", "")
if not _secret_key or _secret_key.startswith("django-insecure"):
    raise ImproperlyConfigured("SECRET_KEY must be set to a real secret key in production")
SECRET_KEY = _secret_key

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS")
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("ALLOWED_HOSTS must list at least one host in production")

CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

# Security hardening. SECURE_SSL_REDIRECT defaults on (the common deployment
# has TLS somewhere upstream); disable via env if the app terminates plain
# HTTP. HSTS stays opt-in: enable only once TLS is confirmed, via
# SECURE_HSTS_SECONDS.
SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

_hsts_seconds = int(os.environ.get("SECURE_HSTS_SECONDS", "0"))
SECURE_HSTS_SECONDS = _hsts_seconds if SECURE_SSL_REDIRECT else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = SECURE_HSTS_SECONDS > 0
SECURE_HSTS_PRELOAD = SECURE_HSTS_SECONDS > 0

# If the app sits behind a TLS-terminating proxy, set e.g.
# SECURE_PROXY_SSL_HEADER="HTTP_X_FORWARDED_PROTO:https" so request.is_secure()
# reflects the client-facing scheme.
_proxy_ssl_header = os.environ.get("SECURE_PROXY_SSL_HEADER", "")
if _proxy_ssl_header:
    SECURE_PROXY_SSL_HEADER = tuple(_proxy_ssl_header.split(":", 1))
