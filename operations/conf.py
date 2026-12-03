"""Environment-backed operational settings with safe defaults."""

from django.conf import settings

DEFAULTS = {
    "PAGE_SIZE": 50,
    "EXPORT_ROW_LIMIT": 5000,
    "SAP_MODE": "deferred",
    "SAP_OUTBOX_ENABLED": True,
    "SAP_MAX_ATTEMPTS": 5,
    "SAP_TIMEOUT_SECONDS": 20,
    "AI_REVIEW_ENABLED": False,
    "AI_PROVIDER": "null",
    "RULES_ENABLED": True,
    "INVOICE_AMOUNT_TOLERANCE": "0.01",
    "STOCK_ADJUSTMENT_THRESHOLD": "500.00",
    "RESERVATION_TTL_DAYS": 14,
    "CONFIRMATION_TTL_MINUTES": 15,
}


def setting(name):
    return getattr(settings, "OPERATIONS", {}).get(name, DEFAULTS[name])
