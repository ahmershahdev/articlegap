from django import template
from django.contrib.staticfiles import finders

register = template.Library()


@register.simple_tag
def codex_ready() -> bool:
    return bool(
        finders.find("articlegap/ui.js")
        and finders.find("articlegap/ui.css")
        and finders.find("articlegap/ui-rtl.css")
    )
