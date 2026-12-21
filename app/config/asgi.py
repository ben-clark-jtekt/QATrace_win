"""ASGI config for the project.

Defaults to production settings; DJANGO_SETTINGS_MODULE can override.
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

application = get_asgi_application()
