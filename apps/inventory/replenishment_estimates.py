from datetime import datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import CharField, Count, Exists, F, OuterRef, Q, Sum
from django.db.models.functions import Cast
from django.utils import timezone

from apps.purchasing.models import PurchaseOrder
from apps.receiving.models import Delivery, DeliveryLine

from .models import IssueRequest, StockMovement

HISTORY_DAYS = 90
QUANTITY_PRECISION = Decimal("0.0001")


def _completed_issues(balance, start, now):
    scope = {
        "tenant_id": balance.tenant_id,
        "warehouse_id": balance.warehouse_id,
        "material_id": balance.material_id,
    }
    acknowledged = IssueRequest.objects.filter(
        **scope,
        status=IssueRequest.Status.ACKNOWLEDGED,
        issued_at__isnull=False,
        acknowledged_at__isnull=False,
        acknowledged_at__lte=now,
        issued_quantity=-OuterRef("quantity"),
    ).annotate(source_key=Cast("pk", CharField())).filter(source_key=OuterRef("source_id"))
    reversals = StockMovement.objects.filter(
        **scope,
        quantity__gt=0,
        created_at__lte=now,
        movement_type__in=[StockMovement.Type.RETURN, StockMovement.Type.ADJUSTMENT],
    ).filter(
        Q(source_type="issue_request", source_id=OuterRef("source_id"))
        | Q(reference=OuterRef("reference"), reference__gt="")
    )
    return StockMovement.objects.filter(
        **scope,
        movement_type=StockMovement.Type.ISSUE,
        quantity__lt=0,
        source_type="issue_request",
        created_at__gte=start,
        created_at__lte=now,
    ).filter(Exists(acknowledged), ~Exists(reversals)).values("source_id").annotate(
        quantity=Sum("quantity"),
        copies=Count("pk"),
    ).filter(copies=1)


def _lead_times(balance, now):
    receipts = DeliveryLine.objects.filter(
        delivery__tenant_id=balance.tenant_id,
        delivery__warehouse_id=balance.warehouse_id,
        delivery__purchase_order__tenant_id=balance.tenant_id,
        delivery__purchase_order__site_id=balance.warehouse.site_id,
        delivery__purchase_order__status__in=PurchaseOrder.APPROVED_STATUSES,
        purchase_order_line__purchase_order_id=F("delivery__purchase_order_id"),
        purchase_order_line__material_id=balance.material_id,
        quantity_accepted__gt=0,
        delivery__status__in=Delivery.ACCEPTED_STATUSES,
        delivery__inspected_at__lte=now,
        delivery__purchase_order__sent_at__lt=F("delivery__inspected_at"),
    ).order_by().values_list(
        "delivery_id",
        "delivery__purchase_order__sent_at",
        "delivery__inspected_at",
    ).distinct()
    return [
        Decimal(delta.days) + (Decimal(delta.seconds) + Decimal(delta.microseconds) / 1_000_000) / 86_400
        for _, sent, accepted in receipts
        for delta in (accepted - sent,)
    ]


def quantity_estimate(balance, physical_count, *, now=None):
    """Return a JSON-safe 90-day estimate without changing stock."""
    now = now or timezone.now()
    zone = timezone.get_current_timezone()
    end_date = timezone.localdate(now, zone)
    start_date = end_date - timedelta(days=HISTORY_DAYS - 1)
    snapshot = {
        "calculated_at": now.isoformat(),
        "window_start": start_date.isoformat(),
        "window_end": end_date.isoformat(),
        "window_days": HISTORY_DAYS,
        "time_zone": str(zone),
        "issue_samples": 0,
        "lead_time_samples": 0,
        "issued_quantity": None,
        "average_daily_issues": None,
        "average_lead_days": None,
        "physical_count": str(physical_count) if physical_count is not None else None,
        "reserved_quantity": str(balance.quantity_reserved),
        "available_position": None,
        "suggested_quantity": None,
    }
    if physical_count is None or physical_count != balance.quantity_on_hand:
        snapshot["unavailable_reason"] = "A physical count matching recorded on-hand is required."
        return snapshot

    start = timezone.make_aware(datetime.combine(start_date, time.min), zone)
    issues = list(_completed_issues(balance, start, now))
    lead_times = _lead_times(balance, now)
    total = -sum((row["quantity"] for row in issues), Decimal(0))
    daily = total / HISTORY_DAYS
    position = physical_count - balance.quantity_reserved
    average_lead = sum(lead_times) / len(lead_times) if lead_times else None
    snapshot.update(
        issue_samples=len(issues),
        lead_time_samples=len(lead_times),
        issued_quantity=str(total),
        average_daily_issues=str(daily),
        average_lead_days=str(average_lead) if lead_times else None,
        available_position=str(position),
    )
    if not issues or not lead_times:
        reasons = []
        if not issues:
            reasons.append("No completed issue records qualify in the 90-day window.")
        if not lead_times:
            reasons.append("No accepted receipts have reliable linked PO dispatch and inspection timestamps.")
        snapshot["unavailable_reason"] = " ".join(reasons)
    else:
        amount = max(Decimal(0), daily * average_lead - position)
        snapshot["suggested_quantity"] = str(amount.quantize(QUANTITY_PRECISION, rounding=ROUND_HALF_UP))
    return snapshot
