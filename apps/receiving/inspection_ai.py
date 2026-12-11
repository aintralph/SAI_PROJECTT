"""Build inspection writing context from a receipt and the inspector's inputs."""

from django.core.exceptions import ValidationError
from django.utils import timezone

from common.templatetags.formatting import clean_number

from .services import inspection_quantities


OVERALL_NOTES = "Overall inspection notes"
LINE_FIELDS = {"Inspection rejection reason", "Inspection rejection notes"}
INSPECTION_GUIDANCE = (
    " The receipt records and item specifications are saved source facts. Accepted and "
    "rejected quantities are proposed entries on the current inspection form. Use only "
    "the item records and observations supplied for this field. Keep quantities and units "
    "as provided. Describe unaccounted quantities only if relevant. An entered rejection "
    "quantity alone does not establish its cause. Never infer damage, condition, compliance, "
    "batch or expiry observations, or that the inspection or stock posting has been completed."
)


def inspection_writing_context(delivery, field, inputs):
    if (
        not isinstance(inputs, dict)
        or not isinstance(field, str)
        or (field != OVERALL_NOTES and field not in LINE_FIELDS)
    ):
        raise ValidationError("Invalid inspection writing request.")
    lines = {str(line.pk): line for line in delivery.lines.all()}
    if field in LINE_FIELDS:
        line_id = inputs.get("line_id")
        if not isinstance(line_id, str) or line_id not in lines:
            raise ValidationError("Choose a line on this delivery.")
        lines = {line_id: lines[line_id]}
    submitted = inputs.get("lines")
    if not isinstance(submitted, list):
        raise ValidationError("Enter the inspection quantities before drafting.")
    entries = {}
    for entry in submitted:
        if not isinstance(entry, dict):
            raise ValidationError("Invalid inspection line.")
        key = entry.get("id")
        if not isinstance(key, str) or key not in lines or key in entries:
            raise ValidationError("Invalid inspection line.")
        if any(not isinstance(entry.get(name), str) for name in ("accepted", "rejected")):
            raise ValidationError("Enter valid inspection quantities.")
        entries[key] = entry
    if entries.keys() != lines.keys():
        raise ValidationError("Enter the inspection quantities before drafting.")

    items = []
    for key, line in lines.items():
        entry = entries[key]
        accepted, rejected = inspection_quantities(line, entry)
        if field in LINE_FIELDS and rejected <= 0:
            raise ValidationError("Enter a rejected quantity before drafting rejection details.")
        po_line = line.purchase_order_line
        item = {
            "material": po_line.description[:300],
            "unit": po_line.unit,
            "expected": clean_number(line.quantity_expected),
            "received": clean_number(line.quantity_received),
            "proposed_accepted": clean_number(accepted),
            "proposed_rejected": clean_number(rejected),
            "unaccounted": clean_number(line.quantity_received - accepted - rejected),
            "specification": po_line.requisition_line.specification[:1000],
            "receiving_note": line.notes,
        }
        if rejected:
            for input_key, label in (("reason", "rejection_reason"), ("notes", "rejection_note")):
                value = entry.get(input_key)
                if isinstance(value, str) and value.strip():
                    item[label] = value.strip()[:1000]
        items.append(item)

    return {
        "delivery": delivery.reference,
        "purchase_order": delivery.purchase_order.reference,
        "supplier": delivery.supplier.name,
        "warehouse": delivery.warehouse.name,
        "received_on": timezone.localtime(delivery.received_at).date().isoformat() if delivery.received_at else "",
        "receiving_notes": delivery.notes[:2000],
        "delivery_document_reference": delivery.evidence_reference,
        "items": items,
    }
