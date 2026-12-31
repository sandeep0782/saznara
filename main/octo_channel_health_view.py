"""Read-only connection center scoped by the existing marketplace account policy."""
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import OuterRef, Subquery
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from main.models import OctoReportIntegration, OctoReportSync
from main.services.octo_channel_health import MARKETPLACE_CAPABILITIES, connection_state, transfer_state

def health_rows(accounts):
    # Correlated subqueries avoid one separate query per seller and never expose token digests.
    latest = OctoReportSync.objects.filter(integration_id=OuterRef("pk")).order_by("-created_at", "-pk")
    processed = latest.filter(status="processed", finished_at__isnull=False)
    data = OctoReportIntegration.objects.filter(account__in=accounts).annotate(
        recent_status=Subquery(latest.values("status")[:1]),
        recent_at=Subquery(latest.values("created_at")[:1]),
        processed_at=Subquery(processed.values("finished_at")[:1]),
    ).values("account_id", "enabled", "expires_at", "updated_at", "last_verified_at",
             "recent_status", "recent_at", "processed_at")
    integrations = {row["account_id"]: row for row in data}
    now = timezone.now()
    rows = []
    for account in accounts:
        item = integrations.get(account.pk, {})
        supported = MARKETPLACE_CAPABILITIES.get(account.marketplace, {}).get("report_transfer", False)
        state, color, checked = connection_state(account.is_active, supported, item.get("enabled"),
            item.get("expires_at"), item.get("last_verified_at"), item.get("updated_at"), now)
        status, transfer_color = transfer_state(item.get("recent_status"))
        rows.append({"account": account, "state": state, "color": color, "checked": checked,
            "expires": item.get("expires_at") if item.get("enabled") else None,
            "recent_at": item.get("recent_at"), "processed_at": item.get("processed_at"),
            "transfer_state": status, "transfer_color": transfer_color, "supported": supported,
            "marketplace_state": "Marketplace access required" if account.is_active else "Account inactive"})
    return rows

@login_required
@never_cache
@require_safe
def octo_channel_health(request, account_id=None):
    from main.views import octo_report_account_scope
    if not request.user.is_active:
        return HttpResponseForbidden("Account unavailable.")
    is_admin, accounts = octo_report_account_scope(request.user)
    accounts = accounts.select_related("seller").order_by("marketplace", "account_name", "pk")
    selected = None
    history = None
    if account_id is not None:
        selected = get_object_or_404(accounts, pk=account_id)
        accounts = accounts.filter(pk=selected.pk)
        # Explicit tenant/account constraint also applies to history and batch link.
        syncs = OctoReportSync.objects.filter(integration__account__in=accounts).order_by("-created_at", "-pk")
        history = Paginator(syncs.values("filename", "status", "detail", "created_at", "finished_at",
            "batch_id", "batch__marketplace_account_id"), 30).get_page(request.GET.get("run_page"))
    # Get a bounded page, then scope the telemetry subquery to its account IDs.
    page = Paginator(accounts, 12).get_page(request.GET.get("page"))
    page_accounts = list(page.object_list)
    scoped = accounts.filter(pk__in=[a.pk for a in page_accounts])
    return render(request, "octo/channel_health.html", {
        "rows": health_rows(scoped), "page": page, "selected": selected, "history": history,
        "is_octo_admin": is_admin,
    })
