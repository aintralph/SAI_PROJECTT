from urllib.parse import urlparse

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.correspondence.ai.gateway import NullProvider, get_provider


class Command(BaseCommand):
    help = "Inspect the AI correspondence provider and optionally run a live check."

    def add_arguments(self, parser):
        parser.add_argument(
            "--live",
            action="store_true",
            help="Send a small review request to the configured provider.",
        )

    def handle(self, *args, **options):
        provider = get_provider()
        endpoint = getattr(settings, "AI_CORRESPONDENCE_ENDPOINT", "")
        self.stdout.write(f"provider: {type(provider).__name__}")
        self.stdout.write(f"model: {getattr(provider, 'model', 'n/a')}")
        self.stdout.write(f"endpoint host: {urlparse(endpoint).netloc or '(empty)'}")
        self.stdout.write(
            f"api key configured: {bool(getattr(settings, 'AI_CORRESPONDENCE_API_KEY', ''))}"
        )
        if isinstance(provider, NullProvider):
            self.stdout.write(
                self.style.WARNING(
                    "The deterministic fallback provider is active. Set "
                    "AI_CORRESPONDENCE_PROVIDER=http (OpenAI-compatible) or "
                    "anthropic, plus endpoint and key, to call a model."
                )
            )
            return
        if not options["live"]:
            self.stdout.write(
                self.style.SUCCESS("Configuration looks usable. Re-run with --live to call it.")
            )
            return
        try:
            result = provider.review(
                subject="Requisition TEST-1 approved",
                body="Reference TEST-1. This is an AI health check.",
                facts={"reference": "TEST-1"},
            )
        except Exception as exc:
            self.stdout.write(self.style.ERROR(f"live check failed: {exc}"))
            return
        self.stdout.write(
            self.style.SUCCESS(
                f"live check ok: verdict={result.output.get('verdict')} "
                f"latency={result.latency_ms}ms "
                f"tokens={result.tokens_in}/{result.tokens_out}"
            )
        )
        self.stdout.write(str(result.output))
