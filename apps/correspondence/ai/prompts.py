"""Versioned prompt builders and deterministic fallback templates."""

import json

from django.template import Context, Template

COMPOSE_SYSTEM = """You compose short, professional business correspondence for an
indirect-materials procurement platform. You never invent facts. Use only the
facts supplied. Never mention a named supplier; use the provided alias. Return
strict JSON with keys: subject (string), body (string), warnings (array of
objects with severity and message). Do not include markdown fences."""

REVIEW_SYSTEM = """You review business correspondence for clarity, tone,
completeness, and factual consistency. You never rewrite the message. Return
strict JSON with keys: verdict (pass, warn, fail), issues (array of objects with
severity, code, message), suggested_edits (array of objects with original and
replacement). Do not include markdown fences."""

REFINE_SYSTEM = """You refine business correspondence without changing facts,
references, quantities, dates, or commercial commitments. Preserve the meaning.
Return strict JSON with keys: subject (string), body (string), warnings (array).
Do not include markdown fences."""

DEFAULT_TEMPLATES = {
    "requisition_approved": {
        "name": "Requisition approved",
        "subject": "Requisition {{ reference }} approved",
        "body": (
            "Dear {{ requester_name }},\n\n"
            "Your requisition {{ reference }} has been approved.\n\n"
            "Items:\n{{ line_summary }}\n\n"
            "Needed by: {{ needed_by }}\n\n"
            "Regards,\nProcurement"
        ),
    },
    "requisition_returned": {
        "name": "Requisition returned for information",
        "subject": "Additional information needed for {{ reference }}",
        "body": (
            "Dear {{ requester_name }},\n\n"
            "Requisition {{ reference }} needs your attention before it can "
            "continue:\n\n{{ note }}\n\n"
            "Please update the request and resubmit it.\n\n"
            "Regards,\nProcurement"
        ),
    },
    "requisition_rejected": {
        "name": "Requisition rejected",
        "subject": "Requisition {{ reference }} rejected",
        "body": (
            "Dear {{ requester_name }},\n\n"
            "Requisition {{ reference }} was not approved.\n\n"
            "Reason: {{ note }}\n\n"
            "You may revise the request through the approved route.\n\n"
            "Regards,\nProcurement"
        ),
    },
    "supplier_follow_up": {
        "name": "Supplier follow-up",
        "subject": "Follow-up on {{ reference }}",
        "body": (
            "Dear {{ supplier_alias }},\n\n"
            "We are following up on {{ reference }}. Please confirm the "
            "outstanding details by {{ needed_by }}.\n\n"
            "Regards,\nProcurement"
        ),
    },
    "general_message": {
        "name": "General message",
        "subject": "Update on {{ reference }}",
        "body": (
            "Dear {{ requester_name }},\n\n"
            "{{ note }}\n\n"
            "Reference: {{ reference }}\n\n"
            "Regards,\nProcurement"
        ),
    },
}


def render_template_text(template_text, facts):
    return Template(template_text).render(Context(facts, autoescape=False)).strip()


def default_template(key):
    return DEFAULT_TEMPLATES.get(key, DEFAULT_TEMPLATES["general_message"])


def compose_prompt(*, template_subject, template_body, facts, tone, channel, language):
    payload = {
        "template_key": "rendered",
        "template_subject": template_subject,
        "template_body": template_body,
        "facts": facts,
        "tone": tone,
        "channel": channel,
        "language": language,
    }
    return COMPOSE_SYSTEM, json.dumps(payload, indent=2, default=str)


def review_prompt(*, subject, body, facts):
    payload = {"subject": subject, "body": body, "facts": facts}
    return REVIEW_SYSTEM, json.dumps(payload, indent=2, default=str)


def refine_prompt(*, subject, body, instruction, tone):
    payload = {
        "subject": subject,
        "body": body,
        "instruction": instruction,
        "tone": tone,
    }
    return REFINE_SYSTEM, json.dumps(payload, indent=2, default=str)
