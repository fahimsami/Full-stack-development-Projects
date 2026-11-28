from decimal import Decimal, InvalidOperation

from django import template
from django.contrib.humanize.templatetags.humanize import intcomma

register = template.Library()


@register.filter
def taka(value):
    """Format an amount as ৳4,000 (whole) or ৳4,000.50."""
    if value is None or value == "":
        return ""
    try:
        d = Decimal(str(value))
    except InvalidOperation:
        return ""
    if d == d.to_integral_value():
        return "৳" + intcomma(int(d))
    return "৳" + intcomma(f"{d:.2f}")
