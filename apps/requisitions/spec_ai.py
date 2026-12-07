"""AI-assisted specification drafting for requisition lines."""

import json

from common.ai import AIProviderError, complete_json

SPEC_SYSTEM = (
    "You write precise, concise procurement specifications for industrial and "
    "indirect materials. Respond with JSON only in the form "
    '{"specification": "..."}. Include measurable attributes such as grade, '
    "dimensions, material, finish, tolerances, and relevant standards when the "
    "item type implies them. Use the item code, item name, quantity, unit, and "
    "estimated price only to understand the item and the scale of the request; "
    "never include prices, commercial terms, or quantities in the specification "
    "text itself. Never invent brands, certifications, or prices. If the request "
    "lacks detail, write a short specification checklist that names the "
    "attributes the buyer must confirm. Keep the result under 700 characters "
    "and use plain text with short sentences."
)


JUSTIFICATION_SYSTEM = (
    "You draft and refine short, factual justifications for urgent internal "
    "requisitions. "
    'Respond with JSON only in the form {"justification": "..."}. '
    "State the business need, why the request is urgent, and what is affected "
    "if the purchase is delayed. When an existing justification is supplied, "
    "refine it: keep the requester's facts and meaning, improve clarity and "
    "conciseness, and never add new facts. When it is empty, draft a concise "
    "generic reason that the requester can adjust. Never invent quantities, "
    "prices, brands, approvals, dates, or consequences. Write in the "
    "requester's voice, keep it under 600 characters, and use plain text with "
    "short sentences."
)


def draft_justification(*, lines, urgency="no", needed_by="", current=""):
    cleaned_lines = []
    for line in lines or []:
        if not isinstance(line, dict):
            continue
        item = str(line.get("item") or "").strip()[:200]
        specification = str(line.get("specification") or "").strip()[:600]
        if not item and not specification:
            continue
        cleaned_lines.append(
            {
                "item": item,
                "quantity": str(line.get("quantity") or "").strip()[:24],
                "unit": str(line.get("unit") or "").strip()[:24],
                "estimated_unit_price": str(
                    line.get("estimated_unit_price") or ""
                ).strip()[:24],
                "specification": specification,
            }
        )
        if len(cleaned_lines) >= 25:
            break
    if not cleaned_lines:
        raise AIProviderError(
            "Add at least one item before drafting a justification."
        )

    payload = {
        "lines": cleaned_lines,
        "urgency": "urgent" if str(urgency).strip().lower() == "yes" else "normal",
        "needed_by": str(needed_by or "").strip()[:40],
        "existing_justification": str(current or "").strip()[:4000],
    }
    if payload["existing_justification"]:
        instruction = (
            "Refine the existing justification for this urgent requisition. "
            "Keep the requester's facts and meaning, make the urgency clear, "
            "and tighten the wording without adding new facts. Return JSON "
            "only."
        )
    else:
        instruction = (
            "Draft a concise generic justification for this urgent "
            "requisition. Explain why the items are needed and what is "
            "affected if the purchase is delayed, using only the supplied "
            "items. Return JSON only."
        )
    user = (
        instruction
        + "\n\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
    )
    parsed, provider = complete_json(JUSTIFICATION_SYSTEM, user)
    justification = str(parsed.get("justification") or "").strip()
    if not justification:
        raise AIProviderError("The AI response did not include a justification.")
    return justification[:2000], provider


def draft_specification(
    *,
    item_name,
    item_type,
    unit,
    description,
    current="",
    item_code="",
    quantity="",
    estimated_unit_price="",
):
    payload = {
        "item_code": (item_code or "").strip()[:60],
        "item_name": (item_name or "").strip()[:200],
        "item_type": item_type or "standard",
        "quantity": (quantity or "").strip()[:24],
        "unit": (unit or "").strip()[:24],
        "estimated_unit_price": (estimated_unit_price or "").strip()[:24],
        "requester_description": (description or "").strip()[:2000],
        "existing_specification": (current or "").strip()[:4000],
    }
    if not any(
        value
        for key, value in payload.items()
        if key not in {"item_type", "estimated_unit_price"}
    ):
        raise AIProviderError("Choose an item or describe it before drafting.")

    user = (
        "Draft the specification for this requisition line. Use the item code, "
        "item name, description, quantity, unit, and estimated price to "
        "understand the item and the scale of the request. Do not put prices, "
        "commercial terms, or quantities in the specification text. "
        "Return JSON only.\n\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
    )
    parsed, provider = complete_json(SPEC_SYSTEM, user)
    specification = str(parsed.get("specification") or "").strip()
    if not specification:
        raise AIProviderError("The AI response did not include a specification.")
    return specification[:2000], provider
