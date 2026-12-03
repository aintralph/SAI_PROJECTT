"""Replay protection middleware for forms that opt in with an idempotency key."""

from django.contrib import messages
from django.http import HttpResponseRedirect

from . import idempotency


class IdempotencyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method != "POST":
            return self.get_response(request)
        key = idempotency.request_key(request)
        if not key:
            return self.get_response(request)
        action = request.path[:80]
        row, created = idempotency.claim(
            request.user,
            key=key,
            action=action,
            request_hash=idempotency.payload_hash(request.POST),
        )
        if not created and idempotency.already_completed(row):
            messages.info(request, "That action was already recorded.")
            target = row.response_reference or request.get_full_path()
            if not target.startswith("/"):
                target = request.get_full_path()
            return HttpResponseRedirect(target)
        request.idempotency_row = row
        response = self.get_response(request)
        if response.status_code in {301, 302} and getattr(
            request, "idempotency_row", None
        ):
            idempotency.complete(
                request.idempotency_row,
                status=response.status_code,
                reference=response.get("Location", ""),
            )
        return response
