"""Per-request context used by audit and integration helpers."""

from contextvars import ContextVar
from uuid import UUID

correlation_id: ContextVar[UUID | None] = ContextVar("correlation_id", default=None)
request_ip: ContextVar[str | None] = ContextVar("request_ip", default=None)
request_user_agent: ContextVar[str] = ContextVar("request_user_agent", default="")


def current_correlation_id():
    return correlation_id.get()


def current_request_ip():
    return request_ip.get()


def current_user_agent():
    return request_user_agent.get()
