import logging
from ipaddress import ip_address

from django.conf import settings
from django.contrib.auth.signals import user_login_failed
from django.db import DatabaseError, transaction
from django.dispatch import receiver

from operations.audit import record_audit

logger = logging.getLogger(__name__)


def _valid_ip(value):
    try:
        return str(ip_address((value or "").strip()))
    except ValueError:
        return None


def _client_ip(request):
    """Return the client IP without trusting client-supplied headers.

    X-Forwarded-For is only used when TRUSTED_PROXY_COUNT is configured, and
    then the address is taken from the trusted proxy depth rather than the
    attacker-controlled first entry.
    """

    if request is None:
        return None
    remote = _valid_ip(request.META.get("REMOTE_ADDR"))
    trusted_proxies = getattr(settings, "TRUSTED_PROXY_COUNT", 0)
    if trusted_proxies <= 0:
        return remote

    chain = [
        part.strip()
        for part in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")
        if part.strip()
    ]
    if remote:
        chain.append(remote)
    if not chain:
        return None
    index = max(len(chain) - 1 - trusted_proxies, 0)
    for candidate in chain[index:]:
        valid = _valid_ip(candidate)
        if valid:
            return valid
    return remote


@receiver(user_login_failed)
def record_failed_login(sender, credentials, request, **kwargs):
    username = ""
    if isinstance(credentials, dict):
        username = str(credentials.get("username", "") or "")
    user_agent = ""
    client_ip = None
    if request is not None:
        user_agent = (request.META.get("HTTP_USER_AGENT") or "")[:300]
        client_ip = _client_ip(request)

    # Audit logging must never turn a failed sign-in into a 500. The savepoint
    # keeps an enclosing transaction usable if the insert is rejected.
    try:
        with transaction.atomic():
            record_audit(
                None,
                "auth",
                username,
                "Login failed",
                old_status="",
                new_status="failed",
                details="Sign-in failed.",
                event="auth.login_failed",
                object_type="auth.user",
                severity="warning",
                actor_role="anonymous",
                ip_address=client_ip,
                user_agent=user_agent,
            )
    except DatabaseError:
        logger.exception("Unable to record failed login audit entry.")
