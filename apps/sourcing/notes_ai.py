"""Draft supplier-facing notes for a new RFQ."""

import json
import re

from common.ai import AIProviderError, complete_json
from common.ai_refinement import DRAFT_RULES, REFINEMENT_RULES, include_details_to_confirm
from common.templatetags.formatting import clean_number


NOTES_SYSTEM = (
    "You write concise, supplier-facing notes for requests for quotations. "
    'Return a JSON object with one plain-text field named "notes". '
    "Draft a short request for unit prices, availability, and delivery lead "
    "times, using the supplied item details and quote deadline when available. Ask suppliers to "
    "flag deviations from specifications. Do not invent deadlines, payment "
    "terms, certifications, sample requirements, or other commercial conditions. "
    "Use concise number formatting, such as 2 pcs rather than 2.0000 pcs "
    "and ₱250 rather than ₱250.0000. Retain meaningful decimals and the "
    "precision of technical specifications. "
    + DRAFT_RULES
)

NOTES_REFINEMENT_SYSTEM = (
    "Complete the buyer's existing supplier instructions for an RFQ. "
    'Return JSON with "notes" as plain text and "details_to_confirm" as an array '
    "of short supplier-facing clarification phrases. Use the selected requisition "
    "items and specifications for context. If the input is a fragment about an "
    "item or its quality, turn it into a complete request to quote it. Ask only "
    "for details needed to clarify the buyer's requests. Do not add commercial "
    "terms, deadlines, certifications, or sample requirements. "
    + REFINEMENT_RULES
)

_DECIMAL = r"[0-9]+(?:,[0-9]{3})*\.[0-9]+"
_NOTES_DECIMALS = re.compile(
    rf"(?:[₱$€£][ \t]*|\b(?:PHP|USD|EUR|GBP)[ \t]+){_DECIMAL}(?!\w|[.,]\d)"
    rf"|(?<![\w.,/-]){_DECIMAL}(?=[ \t]*(?:pcs?|pieces?|units?|sets?|packs?)\b)",
    re.IGNORECASE,
)


def draft_supplier_instructions(*, requisition, current, due_at=None):
    current = current.strip()
    items = []
    if requisition is not None:
        for line in requisition.lines.select_related("material")[:25]:
            items.append(
                {
                    "item": line.display_description[:240],
                    "specification": line.specification[:800],
                    "quantity": clean_number(line.quantity),
                    "unit": line.unit,
                }
            )

    context = {"existing_notes": current, "items": items}
    if due_at is not None:
        context["quotation_deadline"] = due_at.isoformat()
    payload = json.dumps(context, ensure_ascii=False)
    system = NOTES_REFINEMENT_SYSTEM if current else NOTES_SYSTEM
    result, _ = complete_json(system, payload)
    notes = result.get("notes")
    if not isinstance(notes, str) or not notes.strip():
        raise AIProviderError("The AI response did not include supplier instructions.")
    notes = notes.strip()
    if current:
        notes = include_details_to_confirm(notes, result, lead_in="Please confirm")
    return _NOTES_DECIMALS.sub(lambda match: match[0].rstrip("0").rstrip("."), notes)
