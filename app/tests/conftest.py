"""Shared pytest configuration.

Django integration is provided by pytest-django; the settings module is
pinned in pyproject.toml via ``--ds=config.settings.test``, which takes
precedence over the DJANGO_SETTINGS_MODULE environment variable.
The plugin performs ``django.setup()``, runs the ``setup_test_environment`` /
``teardown_test_environment`` lifecycle, and supplies the ``client`` fixture —
do not re-implement that here.

Database access is blocked by default. To write a database-backed test, opt in
explicitly with ``@pytest.mark.django_db`` (or request the ``db`` fixture);
pytest-django then runs it against a throwaway ``test_<name>`` PostgreSQL
database that is created and destroyed per run — never the development
database.
"""
