"""Development settings."""

from .base import *  # noqa: F401,F403

DEBUG = True

# Allow Strategic Lead to approve any PO amount (matches DecimalField max_digits=18, decimal_places=4).
SAI_STRATEGIC_PO_LIMITS = {
    "sai": {"PHP": "50000"},
}
