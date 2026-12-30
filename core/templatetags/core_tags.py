"""Small template helpers for the public site and owner forms."""
from django import template

from core.cities import CITY_SUGGESTIONS

register = template.Library()


@register.simple_tag
def city_suggestions():
    """All Andhra Pradesh cities plus major other cities, for a <datalist>."""
    return CITY_SUGGESTIONS
