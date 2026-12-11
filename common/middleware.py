import uuid

from .access import primary_role
from .context import set_correlation_id, set_request_id


class RequestContextMiddleware:
    """Attach a correlation ID to every request for logs and audit rows."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.request_id = uuid.uuid4()
        request.correlation_id = uuid.uuid4()
        set_request_id(str(request.request_id))
        set_correlation_id(str(request.correlation_id))
        if request.user.is_authenticated:
            request.user._sai_request_role = primary_role(request.user)
        response = self.get_response(request)
        response.headers.setdefault("X-Request-ID", str(request.request_id))
        return response
