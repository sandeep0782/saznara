
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import render, get_object_or_404
from django.views.decorators.http import require_safe
from django.views.decorators.cache import never_cache

from main.models import (
    MarketplaceOrder,
    MarketplaceImportBatch,
    OctoMarketplaceConnection,
    OctoConnectionCapability,
    OctoSyncRun,
    OctoSyncSchedule,
    OctoSyncError,
)

ACTIVE_STATUSES = (
    "queued", "running", "retry_wait"
)


@login_required
@require_safe
@never_cache
def octo_connection_center(request):

    from main.views import octo_report_account_scope

    is_admin, accounts = octo_report_account_scope(
        request.user
    )

    selected = None
    account_id = request.GET.get("account", "")

    if account_id:
        if not account_id.isdigit() or len(account_id) > 18:
            from django.http import Http404
            raise Http404

        selected = get_object_or_404(
            accounts,
            pk=int(account_id),
        )

        accounts = accounts.filter(pk=selected.pk)

    jobs = OctoSyncRun.objects.filter(
        capability__connection__account__in=accounts
    )

    orders = MarketplaceOrder.objects.filter(
        marketplace_account__in=accounts
    )

    reports = MarketplaceImportBatch.objects.filter(
        marketplace_account__in=accounts,
        report_type="orders",
    )

    summary = {
        "accounts": accounts.count(),
        "orders": orders.count(),
        "reports": reports.count(),
        "active_jobs": jobs.filter(
            status__in=ACTIVE_STATUSES
        ).count(),
        "failed_jobs": jobs.filter(
            status="failed"
        ).count(),
        "successful_jobs": jobs.filter(
            status="succeeded"
        ).count(),
    }

    account_page = Paginator(
        accounts, 12
    ).get_page(request.GET.get("page"))

    rows = []

    for account in account_page:

        connections = list(
            OctoMarketplaceConnection.objects.filter(
                account=account
            ).order_by("method")
        )

        capabilities = list(
            OctoConnectionCapability.objects.filter(
                connection__account=account
            ).select_related(
                "connection"
            ).order_by(
                "dataset", "connection__method"
            )
        )

        account_jobs = jobs.filter(
            capability__connection__account=account
        )

        account_reports = reports.filter(
            marketplace_account=account
        )

        rows.append({
            "account": account,
            "connections": connections,
            "capabilities": capabilities,
            "orders": orders.filter(
                marketplace_account=account
            ).count(),
            "reports": account_reports.count(),
            "latest_report": account_reports.filter(
                status="completed",
                report_generated_at__isnull=False,
            ).order_by(
                "-report_generated_at"
            ).first(),
            "active_jobs": account_jobs.filter(
                status__in=ACTIVE_STATUSES
            ).count(),
            "last_success": account_jobs.filter(
                status="succeeded"
            ).order_by("-finished_at").first(),
            "configured_schedules":
                OctoSyncSchedule.objects.filter(
                    capability__connection__account=account,
                    is_enabled=True,
                ).count(),
        })

    history = Paginator(
        jobs.select_related(
            "capability",
            "capability__connection",
            "capability__connection__account",
        ).order_by("-requested_at", "-pk"),
        20,
    ).get_page(request.GET.get("job_page"))

    errors = OctoSyncError.objects.filter(
        run__capability__connection__account__in=accounts
    ).select_related(
        "run"
    ).order_by("-created_at", "-pk")[:10]

    archive_results = []

    # Archive verification is intentionally explicit:
    # do not read every stored file on each page load.
    if selected and request.GET.get("verify_archives") == "1":

        from main.services.octo_archive_integrity import (
            inspect_archive,
        )

        for batch in reports.order_by("-pk")[:10]:

            result = inspect_archive(
                account_id=selected.pk,
                batch_id=batch.pk,
            )

            archive_results.append(result)

    return render(
        request,
        "octo/connection_center.html",
        {
            "is_octo_admin": is_admin,
            "selected": selected,
            "summary": summary,
            "rows": rows,
            "account_page": account_page,
            "history": history,
            "errors": errors,
            "archive_results": archive_results,
        },
    )
