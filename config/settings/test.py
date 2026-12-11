"""Disposable test settings: no hosted database access.

These settings are the default for ``manage.py test`` (see ``manage.py``)::

    .\\venv\\Scripts\\python.exe manage.py test

Tests build an in-memory SQLite database so the hosted PostgreSQL configured in
``.env`` is never touched by migrations, test setup, or teardown. To run the
suite against PostgreSQL instead, pass the desired profile explicitly::

    .\\venv\\Scripts\\python.exe manage.py test --settings=config.settings.dev
"""

from .base import *  # noqa: F401,F403

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}
}
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
AI_ENABLED = False
AI_PROVIDER = "null"
AI_API_KEY = ""
SAI_STRATEGIC_PO_LIMITS = {}

DEBUG = False
