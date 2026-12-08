from decimal import Decimal, InvalidOperation

from django import template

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


@register.filter
def peso(value):
    """Format a monetary value with the Philippine Peso sign."""

    formatted = clean_number(value)
    if formatted.startswith("-"):
        return f"-₱{formatted[1:]}"
    return f"₱{formatted}"
