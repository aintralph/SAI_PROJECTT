"""Request-scoped context variables shared by audit and AI services."""

from contextvars import ContextVar

_request_id = ContextVar("request_id", default="")
_correlation_id = ContextVar("correlation_id", default="")


def set_request_id(value):
    _request_id.set(value or "")


def set_correlation_id(value):
    _correlation_id.set(value or "")


def current_request_id():
    return _request_id.get()


def current_correlation_id():
    return _correlation_id.get()
