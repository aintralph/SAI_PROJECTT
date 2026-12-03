from django.core.management.base import BaseCommand

from operations.compliance import ensure_rules


class Command(BaseCommand):
    help = "Seed or refresh the deterministic compliance rule catalog."

    def handle(self, *args, **options):
        ensure_rules()
        self.stdout.write(self.style.SUCCESS("Compliance rules seeded."))
