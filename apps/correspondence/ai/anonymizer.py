"""Supplier identity redaction for AI prompts and fallback output checks."""

import re

from django.db import transaction

from ..models import SupplierAlias

EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
PHONE_RE = re.compile(r"(?<![\w-])\+?\d[\d\s().-]{7,}\d(?![\w-])")
URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)


def _redact_phone(match):
    digits = re.sub(r"\D", "", match.group(0))
    if 10 <= len(digits) <= 15:
        return "[phone redacted]"
    return match.group(0)


def _alias_label(index):
    letters = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return f"Supplier {letters}"


class SupplierAnonymizer:
    """Deterministically map suppliers to aliases per tenant and campaign."""

    def __init__(self, tenant, campaign="default"):
        self.tenant = tenant
        self.campaign = campaign or "default"

    def alias_for(self, supplier):
        if supplier is None:
            return ""
        with transaction.atomic():
            alias = (
                SupplierAlias.objects.select_for_update()
                .filter(
                    tenant=self.tenant,
                    campaign=self.campaign,
                    supplier=supplier,
                )
                .first()
            )
            if alias is not None:
                return alias.alias
            count = SupplierAlias.objects.filter(
                tenant=self.tenant, campaign=self.campaign
            ).count()
            alias = SupplierAlias.objects.create(
                tenant=self.tenant,
                campaign=self.campaign,
                supplier=supplier,
                alias=_alias_label(count + 1),
            )
            return alias.alias

    def redact(self, text, supplier=None, extra_names=None):
        if not text:
            return "", []
        redactions = []
        alias = self.alias_for(supplier) if supplier is not None else "[supplier]"
        names = set()
        if supplier is not None:
            names.update(
                {
                    supplier.name,
                    supplier.contact_name,
                    supplier.contact_email,
                    supplier.contact_phone,
                }
            )
        for name in extra_names or []:
            if name:
                names.add(str(name))
        for name in sorted(names, key=len, reverse=True):
            pattern = re.compile(re.escape(name), re.IGNORECASE)
            text, count = pattern.subn(alias, text)
            if count:
                redactions.append({"type": "identity", "count": count})
        text, count = EMAIL_RE.subn("[email redacted]", text)
        if count:
            redactions.append({"type": "email", "count": count})
        redacted_text, _ = PHONE_RE.subn(_redact_phone, text)
        if redacted_text != text:
            redactions.append(
                {
                    "type": "phone",
                    "count": redacted_text.count("[phone redacted]"),
                }
            )
        text = redacted_text
        text, count = URL_RE.subn("[link redacted]", text)
        if count:
            redactions.append({"type": "url", "count": count})
        return text, redactions

    def redact_mapping(self, value, supplier=None, extra_names=None):
        redactions = []

        def walk(item):
            nonlocal redactions
            if isinstance(item, dict):
                return {key: walk(val) for key, val in item.items()}
            if isinstance(item, list):
                return [walk(val) for val in item]
            if isinstance(item, tuple):
                return [walk(val) for val in item]
            if isinstance(item, str):
                cleaned, notes = self.redact(
                    item, supplier=supplier, extra_names=extra_names
                )
                redactions.extend(notes)
                return cleaned
            return item

        return walk(value), redactions
