"""Attach a correlation id and request metadata to the current context."""

from uuid import UUID, uuid4

from .context import correlation_id, request_ip, request_user_agent


class RequestContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        supplied = request.headers.get("X-Correlation-ID", "")
        try:
            token = UUID(supplied)
        except (ValueError, TypeError):
            token = uuid4()

        correlation_token = correlation_id.set(token)
        ip_token = request_ip.set(
            request.META.get("REMOTE_ADDR")
            or request.META.get("HTTP_X_FORWARDED_FOR")
            or None
        )
        agent_token = request_user_agent.set(request.headers.get("User-Agent", "")[:300])
        request.correlation_id = token
        try:
            response = self.get_response(request)
        finally:
            correlation_id.reset(correlation_token)
            request_ip.reset(ip_token)
            request_user_agent.reset(agent_token)
        response["X-Correlation-ID"] = str(token)
        return response
