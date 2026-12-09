"""Shared drafting and refinement behavior for workflow writing."""

DRAFT_RULES = (
    "Write a useful draft even when the field is empty and no form details "
    "are available. Use only the known facts relevant to this field. For a "
    "missing essential fact, use a short square-bracket placeholder naming "
    "what the user should enter. Do not invent deadlines, obligations, "
    "approval requirements, or certifications. Omit optional filler, and "
    "never treat a selected record as evidence that an action or event has occurred."
)

REFINEMENT_RULES = (
    "Complete terse or incomplete text with the minimum detail needed for this field. "
    "Use relevant facts supplied in the text or context. Preserve the user's intent, "
    "numbers, dates, units, technical precision, and conditions. Do not invent events, "
    "requirements, reasons, decisions, or commitments. Put necessary unknowns in "
    "details_to_confirm as brief phrases in priority order, using lowercase "
    "except for proper names and identifiers. Be specific and skip catchall "
    "phrases, known details, and optional suggestions. If the text is already "
    "complete, correct only wording that needs it and return an empty details_to_confirm array."
)


def include_details_to_confirm(text, result, *, lead_in="Confirm", max_length=None):
    pending = result.get("details_to_confirm")
    if not isinstance(pending, list):
        return text

    separator = "\n\n"
    if max_length is not None:
        separator = " " if text.endswith((".", "!", "?")) else ". "
    prefix = f"{text}{separator}{lead_in} "
    details = []
    for entry in pending:
        if len(details) == 4:
            break
        if not isinstance(entry, str):
            continue
        detail = " ".join(entry.split()).rstrip(".!?")
        if not detail or detail.casefold() in text.casefold() or detail in details:
            continue

        candidate = prefix + ", ".join([*details, detail]) + "."
        if max_length is not None and len(candidate) > max_length:
            continue
        details.append(detail)

    return prefix + ", ".join(details) + "." if details else text
