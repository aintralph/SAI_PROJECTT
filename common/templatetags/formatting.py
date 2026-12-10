from decimal import Decimal, InvalidOperation

from django import template
from django.contrib.humanize.templatetags.humanize import intcomma

register = template.Library()


@register.filter
def clean_number(value):
    """Format a numeric/Decimal value without insignificant trailing zeros."""

    if value is None or value == "":
        return "0"
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return str(value)
    if not dec.is_finite():
        return str(value)
    if dec == 0:
        return "0"
    text = format(dec, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _currency_prefix(formatted, code):
    if code != "PHP":
        return f"{code} {formatted}"
    if formatted.startswith("-"):
        return f"-₱{formatted[1:]}"
    return f"₱{formatted}"


@register.filter
def peso(value):
    """Format a monetary value with the Philippine Peso sign."""
    return _currency_prefix(clean_number(value), "PHP")


@register.filter
def currency_amount(value, currency):
    return _currency_prefix(clean_number(value), (currency or "PHP").upper())


@register.filter
def grouped_currency_amount(value, currency):
    formatted = intcomma(clean_number(value), use_l10n=False)
    return _currency_prefix(formatted, (currency or "PHP").upper())
