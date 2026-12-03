from .settings import *  # noqa: F401,F403

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

OPERATIONS = {
    **OPERATIONS,  # noqa: F405
    "SAP_OUTBOX_ENABLED": False,
    "AI_REVIEW_ENABLED": False,
}
