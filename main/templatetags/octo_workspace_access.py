"""Sidebar visibility based on the existing server-side marketplace scope."""
from django import template
from django.core.exceptions import PermissionDenied

register = template.Library()

@register.simple_tag
def octo_workspace_role(user):
    from main.views import octo_report_account_scope
    try:
        is_admin, accounts = octo_report_account_scope(user)
    except PermissionDenied:
        return "none"
    if user.is_superuser:
        return "superadmin"
    if is_admin:
        return "admin"
    return "supplier"


@register.simple_tag
def octo_workspace_profile(user, role):
    from main.models import Profile

    if not user.is_authenticated or role in ("admin", "superadmin"):
        return {}

    profile = Profile.objects.filter(
        user=user,
        is_active=True,
        is_approved=True,
        user_role__iexact="Supplier" if role == "supplier" else "Buyer",
    ).first()

    if not profile:
        return {}

    return {
        "company": profile.company,
        "role": profile.user_role.lower(),
    }
