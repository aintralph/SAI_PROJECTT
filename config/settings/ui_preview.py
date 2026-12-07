"""Temporary settings for local UI screenshot capture only."""

from .dev import *  # noqa: F401,F403

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": str(
            __import__("pathlib").Path(
                r"C:\Users\juliu\AppData\Local\Temp\kilo\shot\preview.sqlite3"
            )
        ),
    }
}
CONN_MAX_AGE = 0
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
AI_ENABLED = False
AI_PROVIDER = "null"
AI_API_KEY = ""
