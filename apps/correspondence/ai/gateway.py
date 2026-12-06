"""Provider abstraction for compose, review, and refine."""

from dataclasses import dataclass, field
import hashlib
import json
import time
from urllib import error, request as urlrequest

from django.conf import settings


class AIProviderError(Exception):
    pass


@dataclass
class AIResult:
    ok: bool
    output: dict = field(default_factory=dict)
    provider: str = "null"
    model_name: str = "null"
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0
    cost: float = 0.0
    error: str = ""


class NullProvider:
    """Deterministic fallback so the platform works without an API key."""

    name = "null"
    model = "template-v1"

    def compose(self, *, template_key, subject, body, facts, tone, channel, language):
        warnings = [
            {
                "severity": "info",
                "code": "ai_disabled",
                "message": "No AI provider is configured; the approved template was used.",
            }
        ]
        if tone == "formal":
            body = body.replace("Dear ", "Dear ")
        handler = _handler_for(template_key)
        return AIResult(
            ok=True,
            output={
                "subject": subject,
                "body": body,
                "warnings": warnings,
            },
            provider=self.name,
            model_name=self.model,
        )

    def review(self, *, subject, body, facts):
        issues = []
        if facts.get("reference") and str(facts["reference"]) not in body:
            issues.append(
                {
                    "severity": "warning",
                    "code": "missing_reference",
                    "message": "The reference is missing from the body.",
                }
            )
        verdict = "warn" if issues else "pass"
        return AIResult(
            ok=True,
            output={
                "verdict": verdict,
                "issues": issues,
                "suggested_edits": [],
            },
            provider=self.name,
            model_name=self.model,
        )

    def refine(self, *, subject, body, instruction, tone):
        return AIResult(
            ok=True,
            output={
                "subject": subject,
                "body": body,
                "warnings": [
                    {
                        "severity": "info",
                        "code": "ai_disabled",
                        "message": "No AI provider is configured; the draft was not rewritten.",
                    }
                ],
            },
            provider=self.name,
            model_name=self.model,
        )


def _handler_for(template_key):
    return template_key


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


class HttpProvider:
    """OpenAI-compatible chat-completions provider."""

    name = "http"

    def __init__(self, endpoint, api_key, model, timeout=30, max_tokens=900):
        self.endpoint = _chat_completions_url(endpoint)
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_tokens = max_tokens

    def _chat(self, system, user):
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
            parsed = _extract_json(content)
        except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise AIProviderError(f"AI response could not be parsed: {exc}") from exc
        usage = body.get("usage", {})
        return parsed, usage, latency_ms

    def compose(self, *, template_key, subject, body, facts, tone, channel, language):
        from .prompts import COMPOSE_SYSTEM, compose_prompt

        system, user = compose_prompt(
            template_subject=subject,
            template_body=body,
            facts=facts,
            tone=tone,
            channel=channel,
            language=language,
        )
        parsed, usage, latency_ms = self._chat(system, user)
        return AIResult(
            ok=True,
            output={
                "subject": str(parsed.get("subject") or subject),
                "body": str(parsed.get("body") or body),
                "warnings": parsed.get("warnings", []),
            },
            provider=self.name,
            model_name=self.model,
            tokens_in=int(usage.get("prompt_tokens", 0) or 0),
            tokens_out=int(usage.get("completion_tokens", 0) or 0),
            latency_ms=latency_ms,
        )

    def review(self, *, subject, body, facts):
        from .prompts import review_prompt

        system, user = review_prompt(subject=subject, body=body, facts=facts)
        parsed, usage, latency_ms = self._chat(system, user)
        return AIResult(
            ok=True,
            output={
                "verdict": parsed.get("verdict", "warn"),
                "issues": parsed.get("issues", []),
                "suggested_edits": parsed.get("suggested_edits", []),
            },
            provider=self.name,
            model_name=self.model,
            tokens_in=int(usage.get("prompt_tokens", 0) or 0),
            tokens_out=int(usage.get("completion_tokens", 0) or 0),
            latency_ms=latency_ms,
        )

    def refine(self, *, subject, body, instruction, tone):
        from .prompts import refine_prompt

        system, user = refine_prompt(
            subject=subject, body=body, instruction=instruction, tone=tone
        )
        parsed, usage, latency_ms = self._chat(system, user)
        return AIResult(
            ok=True,
            output={
                "subject": str(parsed.get("subject") or subject),
                "body": str(parsed.get("body") or body),
                "warnings": parsed.get("warnings", []),
            },
            provider=self.name,
            model_name=self.model,
            tokens_in=int(usage.get("prompt_tokens", 0) or 0),
            tokens_out=int(usage.get("completion_tokens", 0) or 0),
            latency_ms=latency_ms,
        )


def _chat_completions_url(endpoint):
    endpoint = (endpoint or "").rstrip("/")
    if endpoint.endswith("/chat/completions"):
        return endpoint
    if endpoint.endswith("/v1"):
        return f"{endpoint}/chat/completions"
    return f"{endpoint}/chat/completions"


def _messages_url(endpoint):
    endpoint = (endpoint or "").rstrip("/")
    if endpoint.endswith("/messages"):
        return endpoint
    if endpoint.endswith("/v1"):
        return f"{endpoint}/messages"
    return f"{endpoint}/v1/messages"


class AnthropicProvider:
    """Anthropic Messages API compatible provider.

    DeepSeek's Anthropic-compatible endpoint is an example:
    https://api.deepseek.com/anthropic -> .../anthropic/v1/messages
    """

    name = "anthropic"

    def __init__(self, endpoint, api_key, model, timeout=30, max_tokens=900):
        self.endpoint = _messages_url(endpoint)
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_tokens = max_tokens

    def _chat(self, system, user):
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
            parsed = _extract_json(content)
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise AIProviderError(
                f"AI response could not be parsed: {exc}; "
                f"content={content[:400]!r}"
            ) from exc
        usage = body.get("usage", {})
        return parsed, usage, latency_ms

    def compose(self, *, template_key, subject, body, facts, tone, channel, language):
        from .prompts import COMPOSE_SYSTEM, compose_prompt

        system, user = compose_prompt(
            template_subject=subject,
            template_body=body,
            facts=facts,
            tone=tone,
            channel=channel,
            language=language,
        )
        parsed, usage, latency_ms = self._chat(system, user)
        return AIResult(
            ok=True,
            output={
                "subject": str(parsed.get("subject") or subject),
                "body": str(parsed.get("body") or body),
                "warnings": parsed.get("warnings", []),
            },
            provider=self.name,
            model_name=self.model,
            tokens_in=int(usage.get("input_tokens", 0) or 0),
            tokens_out=int(usage.get("output_tokens", 0) or 0),
            latency_ms=latency_ms,
        )

    def review(self, *, subject, body, facts):
        from .prompts import review_prompt

        system, user = review_prompt(subject=subject, body=body, facts=facts)
        parsed, usage, latency_ms = self._chat(system, user)
        return AIResult(
            ok=True,
            output={
                "verdict": parsed.get("verdict", "warn"),
                "issues": parsed.get("issues", []),
                "suggested_edits": parsed.get("suggested_edits", []),
            },
            provider=self.name,
            model_name=self.model,
            tokens_in=int(usage.get("input_tokens", 0) or 0),
            tokens_out=int(usage.get("output_tokens", 0) or 0),
            latency_ms=latency_ms,
        )

    def refine(self, *, subject, body, instruction, tone):
        from .prompts import refine_prompt

        system, user = refine_prompt(
            subject=subject, body=body, instruction=instruction, tone=tone
        )
        parsed, usage, latency_ms = self._chat(system, user)
        return AIResult(
            ok=True,
            output={
                "subject": str(parsed.get("subject") or subject),
                "body": str(parsed.get("body") or body),
                "warnings": parsed.get("warnings", []),
            },
            provider=self.name,
            model_name=self.model,
            tokens_in=int(usage.get("input_tokens", 0) or 0),
            tokens_out=int(usage.get("output_tokens", 0) or 0),
            latency_ms=latency_ms,
        )


def _provider_kind():
    raw = str(
        getattr(settings, "AI_CORRESPONDENCE_PROVIDER", "null") or "null"
    ).strip()
    endpoint = str(getattr(settings, "AI_CORRESPONDENCE_ENDPOINT", "") or "")
    if raw.lower().startswith("http"):
        endpoint = endpoint or raw
        raw = "anthropic" if "/anthropic" in endpoint.lower() else "http"
    elif "/anthropic" in endpoint.lower():
        raw = "anthropic"
    return raw.lower(), endpoint


def get_provider():
    if not getattr(settings, "AI_CORRESPONDENCE_ENABLED", True):
        return NullProvider()
    provider, endpoint = _provider_kind()
    api_key = getattr(settings, "AI_CORRESPONDENCE_API_KEY", "")
    model = getattr(settings, "AI_CORRESPONDENCE_MODEL", "gpt-4.1-mini")
    timeout = getattr(settings, "AI_CORRESPONDENCE_TIMEOUT", 30)
    max_tokens = getattr(settings, "AI_CORRESPONDENCE_MAX_TOKENS", 900)
    if provider == "anthropic" and endpoint and api_key:
        return AnthropicProvider(
            endpoint, api_key, model, timeout=timeout, max_tokens=max_tokens
        )
    if provider in {"http", "openai"} and endpoint and api_key:
        return HttpProvider(
            endpoint, api_key, model, timeout=timeout, max_tokens=max_tokens
        )
    return NullProvider()


def prompt_hash(system, user):
    return hashlib.sha256(f"{system}\n{user}".encode("utf-8")).hexdigest()
