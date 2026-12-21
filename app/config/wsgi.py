"""WSGI config for the project.

Defaults to production settings; DJANGO_SETTINGS_MODULE can override.
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

application = get_wsgi_application()
