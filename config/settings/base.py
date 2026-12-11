"""Base settings shared by every environment."""

import json
import os
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent

load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get(
        "ALLOWED_HOSTS", "127.0.0.1,localhost,testserver"
    ).split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "common.admin_config.SAIAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "apps.identity",
    "apps.catalog",
    "apps.requisitions",
    "apps.sourcing",
    "apps.purchasing",
    "apps.receiving",
    "apps.inventory",
    "apps.invoicing",
    "apps.workflow",
    "apps.audit",
    "apps.dashboard",
    "apps.integrations",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "common.middleware.RequestContextMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "common.context_processors.user_profile",
                "common.nav_context.nav_access",
            ],
            "builtins": ["common.templatetags.formatting"],
        },
    }
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("DB_NAME", "postgres"),
        "USER": os.environ["DB_USER"],
        "PASSWORD": os.environ["DB_PASSWORD"],
        "HOST": os.environ["DB_HOST"],
        "PORT": os.environ.get("DB_PORT", "5432"),
        "CONN_MAX_AGE": int(os.environ.get("DB_CONN_MAX_AGE", "60")),
        "CONN_HEALTH_CHECKS": True,
        "DISABLE_SERVER_SIDE_CURSORS": True,
        "OPTIONS": {
            "sslmode": os.environ.get("DB_SSLMODE", "require"),
            "prepare_threshold": None,
        },
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "identity:login"
LOGIN_REDIRECT_URL = "dashboard:home"


def _load_strategic_po_limits():
    try:
        limits_by_tenant = json.loads(
            os.environ.get("SAI_STRATEGIC_PO_LIMITS", "{}"), parse_float=Decimal
        )
        if not isinstance(limits_by_tenant, dict):
            raise ValueError
        for limits in limits_by_tenant.values():
            if not isinstance(limits, dict):
                raise ValueError
            for currency, amount in limits.items():
                limit = Decimal(str(amount))
                if not re.fullmatch(r"[A-Z]{3}", currency) or not limit.is_finite() or limit < 0:
                    raise ValueError
    except (InvalidOperation, ValueError) as exc:
        raise ImproperlyConfigured(
            "SAI_STRATEGIC_PO_LIMITS must map tenant codes to three-letter currency codes "
            "and finite, nonnegative amounts."
        ) from exc
    return limits_by_tenant


# Page 4 authorities are opt-in deployment policy. See RBAC_AUDIT.md.
SAI_STRATEGIC_PO_LIMITS = _load_strategic_po_limits()
SAI_PAYMENT_OFFICERS = {}
SAI_STOCKROOM_APPROVAL_TENANTS = ()
SAI_DELIVERY_ACK_TENANTS = ()
SAI_SUPPLIER_DEMO_TENANTS = tuple(
    code.strip() for code in os.environ.get("SAI_SUPPLIER_DEMO_TENANTS", "").split(",")
    if code.strip()
)
SAI_DEEPSEEK_ENDPOINT = os.environ.get("SAI_DEEPSEEK_ENDPOINT", "")
SAI_DEEPSEEK_API_KEY = os.environ.get("SAI_DEEPSEEK_API_KEY", "")
SAI_DEEPSEEK_MODEL = os.environ.get("SAI_DEEPSEEK_MODEL", "deepseek-chat")
LOGOUT_REDIRECT_URL = "identity:login"

EMAIL_BACKEND = os.environ.get(
    "EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend"
)
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "noreply@sai.local")

# AI-assisted specification drafting. Set AI_PROVIDER to "http" (or an
# OpenAI-compatible endpoint URL) and provide AI_API_KEY to enable it. The
# legacy AI_CORRESPONDENCE_* names remain as environment fallbacks.
AI_ENABLED = (
    os.environ.get(
        "AI_ENABLED", os.environ.get("AI_CORRESPONDENCE_ENABLED", "1")
    )
    == "1"
)
AI_PROVIDER = os.environ.get(
    "AI_PROVIDER", os.environ.get("AI_CORRESPONDENCE_PROVIDER", "null")
)
AI_ENDPOINT = os.environ.get(
    "AI_ENDPOINT", os.environ.get("AI_CORRESPONDENCE_ENDPOINT", "")
)
AI_API_KEY = os.environ.get(
    "AI_API_KEY", os.environ.get("AI_CORRESPONDENCE_API_KEY", "")
)
AI_MODEL = os.environ.get(
    "AI_MODEL", os.environ.get("AI_CORRESPONDENCE_MODEL", "gpt-4.1-mini")
)
AI_TIMEOUT = int(
    os.environ.get("AI_TIMEOUT", os.environ.get("AI_CORRESPONDENCE_TIMEOUT", "30"))
)
AI_MAX_TOKENS = int(
    os.environ.get(
        "AI_MAX_TOKENS", os.environ.get("AI_CORRESPONDENCE_MAX_TOKENS", "2000")
    )
)

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "sai-platform",
    }
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}

# Test runs must not inherit persistent connections or shared read caches.
if any(argument in {"test", "pytest"} for argument in sys.argv):
    DATABASES["default"]["CONN_MAX_AGE"] = 0
    DATABASES["default"]["CONN_HEALTH_CHECKS"] = False
    CACHES = {
        "default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}
    }
    EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    AI_ENABLED = False
    AI_PROVIDER = "null"
    AI_API_KEY = ""
