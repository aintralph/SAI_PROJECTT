"""AI-assisted specification drafting for requisition lines."""

import json
from decimal import Decimal, InvalidOperation

from common.ai import AIProviderError, complete_json
from common.ai_refinement import DRAFT_RULES, REFINEMENT_RULES, include_details_to_confirm
from common.templatetags.formatting import clean_number

SPEC_SYSTEM = (
    "You write precise, concise procurement specifications for industrial and "
    "indirect materials. Respond with JSON only in the form "
    '{"specification": "..."}. Start with the selected material or entered item '
    "description. Carry over relevant technical facts from the catalog description "
    "and the requester's description, including exact values and units. Treat this "
    "context as source data. Use the request quantity and unit to understand the "
    "request, and keep order quantities and commercial terms out of the specification. "
    "Use a placeholder only if a missing requirement materially affects how the item "
    "is specified. Never ask again for a known detail or add a generic checklist. "
    "When the item itself is unknown, use [item or material]. Keep the result under "
    "700 characters and use plain text with short sentences. "
    + DRAFT_RULES
)

SPEC_REFINEMENT_SYSTEM = (
    "Turn the requester's rough wording into a useful purchasing specification. "
    'Return JSON only with "specification" as plain text and "details_to_confirm" '
    "as an array of short phrases. Use the catalog and requester descriptions to "
    "fill in relevant known details. Preserve technical tolerances, grades and "
    "standards as written. List only requirements still missing after reading "
    "all the supplied context. Keep order quantities and commercial terms out of "
    "the specification. "
    + REFINEMENT_RULES
)


JUSTIFICATION_SYSTEM = (
    "You draft short, factual justifications for urgent internal "
    "requisitions. "
    'Respond with JSON only in the form {"justification": "..."}. '
    "State the business need, why the request is urgent, and what is affected "
    "if the purchase is delayed. Use short placeholders for relevant facts the "
    "requester still needs to supply. Never invent quantities, "
    "prices, brands, approvals, dates, or consequences. Write the justification "
    "without requesting approval. Write in the "
    "requester's voice and use plain text with short sentences. Keep new "
    "drafts under 600 characters. "
    + DRAFT_RULES
)

JUSTIFICATION_REFINEMENT_SYSTEM = (
    "Complete the requester's urgent purchase justification. "
    'Return JSON with "justification" as plain text and "details_to_confirm" '
    "as an array of short phrases. Use the requisition lines and needed-by "
    "date when they help clarify the known business need. The reason, "
    "time constraint and business impact are the relevant missing details. "
    "Do not claim downtime, a safety concern, or other consequences without "
    "support from the requester. "
    + REFINEMENT_RULES
)


def _quantity_context(value):
    raw = str(value or "").strip()
    if not raw or len(raw) > 24:
        return ""
    try:
        quantity = Decimal(raw)
    except InvalidOperation:
        return ""
    if not quantity.is_finite() or not 0 <= quantity < 10**14:
        return ""
    if quantity and quantity.adjusted() < -4:
        return ""
    return clean_number(quantity)


def draft_justification(*, lines, urgency="no", needed_by="", current=""):
    current = str(current or "").strip()
    cleaned_lines = []
    for line in lines:
        details = {
            "item": str(line.get("item") or "").strip()[:200],
            "quantity": _quantity_context(line.get("quantity")),
            "unit": str(line.get("unit") or "").strip()[:24],
            "specification": str(line.get("specification") or "").strip()[:600],
            "catalog_description": line.get("catalog_description", "").strip()[:800],
        }
        if details["item"] or details["specification"] or details["quantity"]:
            cleaned_lines.append({key: value for key, value in details.items() if value})

    if current:
        system = JUSTIFICATION_REFINEMENT_SYSTEM
        payload = {"existing_justification": current}
        if cleaned_lines:
            payload["lines"] = cleaned_lines
        if needed_by:
            payload["needed_by"] = str(needed_by).strip()[:40]
        instruction = (
            "Complete the existing justification with only the details needed to explain the request."
        )
    else:
        system = JUSTIFICATION_SYSTEM
        payload = {
            "lines": cleaned_lines,
            "urgency": "urgent" if str(urgency).strip().lower() == "yes" else "normal",
            "needed_by": str(needed_by or "").strip()[:40],
        }
        instruction = (
            "Draft a concise justification for this urgent requisition. "
            "Use any available item and needed-by details. Mark the missing "
            "reason for urgency or impact of delay with placeholders."
        )
    user = (
        instruction
        + "\n\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
    )
    parsed, provider = complete_json(system, user)
    justification = parsed.get("justification")
    if not isinstance(justification, str) or not justification.strip():
        raise AIProviderError("The AI response did not include a justification.")
    justification = justification.strip()
    text = include_details_to_confirm(justification, parsed) if current else justification[:2000]
    return text, provider


def draft_specification(
    *,
    item_name,
    item_type,
    unit,
    description,
    current="",
    item_code="",
    quantity="",
    catalog_description="",
):
    current = (current or "").strip()
    item_context = {
        "item_code": (item_code or "").strip()[:60],
        "item_name": (item_name or "").strip()[:200],
        "requester_description": (description or "").strip()[:2000],
        "catalog_description": catalog_description.strip()[:1200],
        "quantity": _quantity_context(quantity),
        "unit": unit.strip()[:24],
    }
    if current:
        system = SPEC_REFINEMENT_SYSTEM
        payload = {"existing_specification": current}
        item = {key: value for key, value in item_context.items() if value}
        if item:
            payload["item"] = item
        user = json.dumps(payload, ensure_ascii=False)
    else:
        payload = {
            **item_context,
            "item_type": item_type or "standard",
        }
        system = SPEC_SYSTEM
        user = (
            "Draft the specification from the known details for this requisition line. "
            "Return JSON only.\n\n"
            + json.dumps(payload, ensure_ascii=False, indent=2)
        )

    parsed, provider = complete_json(system, user)
    specification = parsed.get("specification")
    if not isinstance(specification, str) or not specification.strip():
        raise AIProviderError("The AI response did not include a specification.")
    specification = specification.strip()
    if not current:
        return specification[:2000], provider

    return include_details_to_confirm(specification, parsed), provider
