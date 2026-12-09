from django.conf import settings
from django.core.management.base import BaseCommand

from apps.integrations.models import OutboxEvent
from apps.integrations.supplier_demo import (
    EXPECTED_DELIVERY, INVOICE_DRAFT, REVISED_QUOTE, process_supplier_demo,
)


class Command(BaseCommand):
    help = "Process supplier demo previews in configured demo workspaces."

    def handle(self, *args, **options):
        events = OutboxEvent.objects.filter(
            tenant__code__in=settings.SAI_SUPPLIER_DEMO_TENANTS,
            tenant__is_active=True,
            event_type__in=[REVISED_QUOTE, EXPECTED_DELIVERY, INVOICE_DRAFT],
            status__in=[OutboxEvent.Status.PENDING, OutboxEvent.Status.FAILED],
        ).select_related("tenant")
        completed = sum(process_supplier_demo(event) for event in events[:50])
        self.stdout.write(f"Processed {completed} supplier demo previews.")
