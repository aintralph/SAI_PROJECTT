from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.correspondence.services import compose_for_requisition
from apps.integrations.models import OutboxEvent
from apps.requisitions.models import Requisition


class Command(BaseCommand):
    help = "Process pending outbox events (correspondence and integrations)."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=50)

    def handle(self, *args, **options):
        now = timezone.now()
        events = (
            OutboxEvent.objects.filter(
                Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now),
                status__in=[OutboxEvent.Status.PENDING, OutboxEvent.Status.FAILED],
            )
            .order_by("created_at")[: options["limit"]]
        )
        processed = 0
        failed = 0
        for candidate in list(events):
            try:
                with transaction.atomic():
                    event = OutboxEvent.objects.select_for_update().get(
                        pk=candidate.pk
                    )
                    if event.status not in {
                        OutboxEvent.Status.PENDING,
                        OutboxEvent.Status.FAILED,
                    }:
                        continue
                    self.process(event)
                    event.status = OutboxEvent.Status.PUBLISHED
                    event.published_at = timezone.now()
                    event.last_error = ""
                    event.save(
                        update_fields=[
                            "status",
                            "published_at",
                            "last_error",
                            "updated_at",
                        ]
                    )
                processed += 1
                self.stdout.write(
                    self.style.SUCCESS(f"published {event.event_type} #{event.pk}")
                )
            except Exception as exc:  # noqa: BLE001 - worker boundary
                failed += 1
                event = OutboxEvent.objects.get(pk=candidate.pk)
                event.attempts += 1
                event.last_error = str(exc)[:2000]
                event.status = (
                    OutboxEvent.Status.DEAD
                    if event.attempts >= 5
                    else OutboxEvent.Status.FAILED
                )
                if event.status != OutboxEvent.Status.DEAD:
                    event.next_attempt_at = timezone.now() + timedelta(
                        minutes=min(2**event.attempts, 60)
                    )
                event.save(
                    update_fields=[
                        "attempts",
                        "last_error",
                        "status",
                        "next_attempt_at",
                        "updated_at",
                    ]
                )
                self.stderr.write(
                    self.style.ERROR(f"failed {candidate.event_type}: {exc}")
                )
        self.stdout.write(
            f"processed={processed} failed={failed} pending={OutboxEvent.objects.filter(status=OutboxEvent.Status.PENDING).count()}"
        )

    def process(self, event):
        if event.event_type != "correspondence.requisition_action":
            raise ValueError(f"Unsupported outbox event: {event.event_type}")
        payload = event.payload or {}
        requisition = (
            Requisition.objects.select_related("requester")
            .prefetch_related("lines__material")
            .get(pk=payload["requisition_id"], tenant=event.tenant)
        )
        User = get_user_model()
        actor = None
        actor_id = payload.get("actor_id")
        if actor_id:
            actor = User.objects.filter(pk=actor_id).first()
        compose_for_requisition(
            requisition=requisition,
            actor=actor or requisition.requester,
            action=str(payload.get("action") or "general"),
            note=str(payload.get("note") or ""),
        )
