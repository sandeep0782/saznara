
"""
Meesho archived report inspection.

Read-only service. No marketplace retrieval,
order processing or authorization changes.
"""

from main.models import (
    MarketplaceAccount,
    MarketplaceImportBatch,
)

from main.services.octo_adapters.base import (
    OctoAdapterError,
)

from main.services.octo_report_version import (
    get_latest_order_report,
)


def get_meesho_account(account_id):

    account = (
        MarketplaceAccount.objects
        .filter(
            pk=account_id,
            marketplace="MEESHO",
            is_active=True,
        )
        .first()
    )

    if account is None:
        raise OctoAdapterError(
            "MEESHO_ACCOUNT_NOT_AVAILABLE"
        )

    return account


def inspect_archived_report(
    *,
    account_id,
    batch_id,
):

    account = get_meesho_account(account_id)

    batch = (
        MarketplaceImportBatch.objects
        .filter(
            pk=batch_id,
            marketplace_account_id=account.pk,
        )
        .first()
    )

    if batch is None:
        raise OctoAdapterError(
            "REPORT_NOT_FOUND"
        )

    if batch.report_type != "orders":
        return "UNSUPPORTED_REPORT_TYPE"

    if batch.status != "completed":
        return "REPORT_IMPORT_INCOMPLETE"

    if batch.processing_runs.filter(
        status="completed"
    ).exists():
        return "ALREADY_PROCESSED"

    if batch.report_generated_at is None:
        return "REPORT_VERSION_UNKNOWN"

    unknown_versions = (
        MarketplaceImportBatch.objects
        .filter(
            marketplace_account_id=account.pk,
            report_type="orders",
            status="completed",
            report_generated_at__isnull=True,
        )
        .exists()
    )

    if unknown_versions:
        return "HISTORICAL_VERSION_REVIEW_REQUIRED"

    latest = get_latest_order_report(account.pk, batch.period_start, batch.period_end)

    if latest is None:
        return "LATEST_REPORT_NOT_AVAILABLE"

    if latest.pk != batch.pk:
        return "HISTORICAL_REPORT_REVIEW_REQUIRED"

    if batch.processing_runs.filter(
        status="processing"
    ).exists():
        return "PROCESSING_ALREADY_STARTED"

    if batch.processing_runs.filter(
        status="failed"
    ).exists():
        return "RETRY_CANDIDATE"

    return "READY_FOR_PROCESSING"


def inspect_meesho_reports(
    *,
    account_id,
    limit=100,
):

    if (
        type(limit) is not int
        or not 1 <= limit <= 1000
    ):
        raise OctoAdapterError(
            "INVALID_REPORT_LIMIT"
        )

    account = get_meesho_account(account_id)

    queryset = (
        MarketplaceImportBatch.objects
        .filter(
            marketplace_account_id=account.pk,
            report_type="orders",
        )
        .order_by("-pk")
    )

    results = []

    for batch in queryset[:limit]:

        results.append({
            "batch_id": batch.pk,
            "report_type": batch.report_type,
            "import_status": batch.status,
            "report_generated_at": (
                batch.report_generated_at
            ),
            "assessment": inspect_archived_report(
                account_id=account.pk,
                batch_id=batch.pk,
            ),
            "completed_runs": (
                batch.processing_runs
                .filter(status="completed")
                .count()
            ),
            "failed_runs": (
                batch.processing_runs
                .filter(status="failed")
                .count()
            ),
        })

    return results
