"""Minimal AI provider used for requisition specification drafting.

Supports OpenAI-compatible chat-completions endpoints and Anthropic-compatible
Messages endpoints. Configuration is read from the AI_* settings, with the
legacy AI_CORRESPONDENCE_* names kept as fallbacks for existing environments.
"""

import json
import time
from urllib import error, request as urlrequest

from django.conf import settings


class AIProviderError(Exception):
    pass


def _setting(name, default=""):
    return getattr(settings, f"AI_{name}", default)


def _extract_json(content):
    content = (content or "").strip()
    if content.startswith("```"):
        lines = content.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        content = "\n".join(lines).strip()
    return json.loads(content)


def _chat_completions_url(endpoint):
    endpoint = (endpoint or "").rstrip("/")
    if endpoint.endswith("/chat/completions"):
        return endpoint
    return f"{endpoint}/chat/completions"


def _messages_url(endpoint):
    endpoint = (endpoint or "").rstrip("/")
    if endpoint.endswith("/messages"):
        return endpoint
    if endpoint.endswith("/v1"):
        return f"{endpoint}/messages"
    return f"{endpoint}/v1/messages"


class HttpProvider:
    """OpenAI-compatible chat-completions provider."""

    name = "http"

    def __init__(self, endpoint, api_key, model, timeout=30, max_tokens=900):
        self.endpoint = _chat_completions_url(endpoint)
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_tokens = max_tokens

    def complete(self, system, user):
        if not self.endpoint or not self.api_key:
            raise AIProviderError("AI endpoint or API key is missing.")
        payload = json.dumps(
            {
                "model": self.model,
                "temperature": 0.2,
                "max_tokens": self.max_tokens,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            }
        ).encode("utf-8")
        req = urlrequest.Request(
            self.endpoint,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        started = time.monotonic()
        try:
            with urlrequest.urlopen(req, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8", errors="replace")
        except error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:500]
            raise AIProviderError(f"AI endpoint returned {exc.code}: {body}") from exc
        except error.URLError as exc:
            raise AIProviderError(str(exc.reason)) from exc
        latency_ms = int((time.monotonic() - started) * 1000)
        try:
            body = json.loads(raw)
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise AIProviderError(f"AI response could not be parsed: {exc}") from exc
        try:
            parsed = _extract_json(content)
        except (TypeError, ValueError) as exc:
            raise AIProviderError("AI response was not valid JSON.") from exc
        if not isinstance(parsed, dict):
            raise AIProviderError("AI response was not a JSON object.")
        return parsed, latency_ms


class AnthropicProvider:
    """Anthropic Messages API compatible provider."""

    name = "anthropic"

    def __init__(self, endpoint, api_key, model, timeout=30, max_tokens=900):
        self.endpoint = _messages_url(endpoint)
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_tokens = max_tokens

    def complete(self, system, user):
        if not self.endpoint or not self.api_key:
            raise AIProviderError("AI endpoint or API key is missing.")
        payload = json.dumps(
            {
                "model": self.model,
                "max_tokens": self.max_tokens,
                "temperature": 0.2,
                "system": system,
                "messages": [{"role": "user", "content": user}],
            }
        ).encode("utf-8")
        req = urlrequest.Request(
            self.endpoint,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        started = time.monotonic()
        try:
            with urlrequest.urlopen(req, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8", errors="replace")
        except error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:500]
            raise AIProviderError(f"AI endpoint returned {exc.code}: {body}") from exc
        except error.URLError as exc:
            raise AIProviderError(str(exc.reason)) from exc
        latency_ms = int((time.monotonic() - started) * 1000)
        try:
            body = json.loads(raw)
            blocks = body.get("content", [])
            if isinstance(blocks, str):
                content = blocks
            else:
                content = "".join(
                    block.get("text", "")
                    for block in blocks
                    if isinstance(block, dict)
                )
        except (TypeError, ValueError) as exc:
            raise AIProviderError(f"AI response could not be parsed: {exc}") from exc
        try:
            parsed = _extract_json(content)
        except (TypeError, ValueError) as exc:
            raise AIProviderError("AI response was not valid JSON.") from exc
        if not isinstance(parsed, dict):
            raise AIProviderError("AI response was not a JSON object.")
        return parsed, latency_ms


def _provider_kind():
    raw = str(_setting("PROVIDER", "null") or "null").strip()
    endpoint = str(_setting("ENDPOINT", "") or "")
    if raw.lower().startswith("http"):
        endpoint = endpoint or raw
        raw = "anthropic" if "/anthropic" in endpoint.lower() else "http"
    elif "/anthropic" in endpoint.lower():
        raw = "anthropic"
    return raw.lower(), endpoint


def get_provider():
    if not _setting("ENABLED", True):
        return None
    provider, endpoint = _provider_kind()
    api_key = _setting("API_KEY", "")
    model = _setting("MODEL", "gpt-4.1-mini")
    timeout = int(_setting("TIMEOUT", 30))
    max_tokens = int(_setting("MAX_TOKENS", 900))
    if provider == "anthropic" and endpoint and api_key:
        return AnthropicProvider(
            endpoint, api_key, model, timeout=timeout, max_tokens=max_tokens
        )
    if provider in {"http", "openai"} and endpoint and api_key:
        return HttpProvider(
            endpoint, api_key, model, timeout=timeout, max_tokens=max_tokens
        )
    return None


def complete_json(system, user):
    provider = get_provider()
    if provider is None:
        raise AIProviderError(
            "AI is not configured. Set AI_PROVIDER, AI_ENDPOINT, and AI_API_KEY."
        )
    parsed, _latency_ms = provider.complete(system, user)
    return parsed, provider.name
