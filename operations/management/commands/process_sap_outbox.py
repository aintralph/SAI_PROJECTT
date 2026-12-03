from django.core.management.base import BaseCommand
from django.utils import timezone

from operations import conf
from operations.models import SapPosting
from operations.services import process_sap_posting


class Command(BaseCommand):
    help = "Process due SAP outbox postings."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=50)
        parser.add_argument("--kind", default="")

    def handle(self, *args, **options):
        queryset = SapPosting.objects.filter(
            status__in=[SapPosting.Status.PENDING, SapPosting.Status.DEFERRED]
        ).filter(
            models_q()
        )
        if options["kind"]:
            queryset = queryset.filter(kind=options["kind"])
        if conf.setting("SAP_MODE") != "live":
            self.stdout.write(
                self.style.WARNING(
                    "SAP_MODE is not live; postings remain deferred and no adapter is called."
                )
            )
            return
        processed = 0
        for posting in queryset.order_by("requested_at")[: options["limit"]]:
            process_sap_posting(posting.pk)
            processed += 1
        self.stdout.write(self.style.SUCCESS(f"Processed {processed} SAP posting(s)."))


def models_q():
    from django.db.models import Q

    return Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=timezone.now())
