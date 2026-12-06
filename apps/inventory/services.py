from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.audit.services import record_event

from .models import StockBalance, StockMovement


@transaction.atomic
def post_movement(
    *,
    actor,
    warehouse,
    material,
    movement_type,
    quantity,
    unit_cost=Decimal("0"),
    reference="",
    note="",
    source_type="",
    source_id="",
):
    quantity = Decimal(str(quantity))
    if quantity == 0:
        raise ValidationError("Movement quantity cannot be zero.")
    if movement_type in {
        StockMovement.Type.ISSUE,
    } and quantity > 0:
        quantity = -quantity
    if movement_type in {
        StockMovement.Type.RECEIPT,
        StockMovement.Type.RETURN,
    } and quantity < 0:
        quantity = -quantity

    balance, _ = StockBalance.objects.select_for_update().get_or_create(
        tenant=warehouse.tenant,
        warehouse=warehouse,
        material=material,
        defaults={"quantity_on_hand": 0},
    )
    new_quantity = balance.quantity_on_hand + quantity
    if new_quantity < 0:
        raise ValidationError(
            f"Insufficient stock for {material}. On hand: {balance.quantity_on_hand}."
        )
    balance.quantity_on_hand = new_quantity
    balance.last_movement_at = timezone.now()
    balance.save(
        update_fields=["quantity_on_hand", "last_movement_at", "updated_at"]
    )
    movement = StockMovement.objects.create(
        tenant=warehouse.tenant,
        warehouse=warehouse,
        material=material,
        movement_type=movement_type,
        quantity=quantity,
        unit_cost=unit_cost,
        reference=reference[:80],
        note=note,
        source_type=source_type[:60],
        source_id=str(source_id)[:80],
        created_by=actor,
    )
    record_event(
        actor=actor,
        tenant=warehouse.tenant,
        action=f"stock.{movement_type}",
        entity_type="material",
        entity_id=material.code,
        summary=f"{movement.get_movement_type_display()} {quantity} {material.unit}",
        after={
            "warehouse": warehouse.code,
            "quantity": str(quantity),
            "balance": str(new_quantity),
            "reference": reference,
        },
    )
    return movement
