from django import template
from main.thumbnail_service import get_thumbnail_url

register = template.Library()


@register.filter(name="sku_thumbnail")
def sku_thumbnail(value):
    return get_thumbnail_url(value)
