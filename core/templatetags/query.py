"""Template tags that keep query-string filters while paging or sorting."""
from django import template

register = template.Library()


@register.simple_tag(takes_context=True)
def querystring(context, **kwargs):
    query = context.get("request").GET.copy() if context.get("request") else {}
    if hasattr(query, "copy"):
        for key, value in kwargs.items():
            if value in (None, ""):
                query.pop(key, None)
            else:
                query[key] = value
        return query.urlencode()
    return ""
