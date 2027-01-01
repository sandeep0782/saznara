"""Read-only assessment of Meesho report filename ordering."""

from main.models import MarketplaceImportBatch

from main.services.octo_report_timestamp import (
    get_meesho_report_time_window,
    compare_meesho_report_windows,
)


def assess_meesho_report_version(*, account_id, filename, period_aware=False):

    incoming = get_meesho_report_time_window(filename)

    reports = MarketplaceImportBatch.objects.filter(
        marketplace_account_id=account_id,
        marketplace_account__marketplace="MEESHO",
        marketplace_account__is_active=True,
        report_type="orders",
        status="completed",
    ).order_by("-report_generated_at", "-pk")

    comparisons = []

    for batch in reports:

        try:
            existing = get_meesho_report_time_window(
                batch.file_name
            )

            comparison = compare_meesho_report_windows(incoming, existing)
            if period_aware and (
                incoming["period_end"] < existing["period_start"]
                or incoming["period_start"] > existing["period_end"]
            ):
                continue

        except ValueError:
            comparison = "review_required"

        comparisons.append({
            "batch_id": batch.pk,
            "comparison": comparison,
        })

    states = {
        row["comparison"]
        for row in comparisons
    }

    if "review_required" in states:
        decision = "HISTORICAL_REVIEW_REQUIRED"

    elif "older" in states:
        decision = "OLDER_REPORT"

    elif "ambiguous" in states:
        decision = "AMBIGUOUS_REPORT_VERSION"

    elif comparisons:
        decision = "NEWER_FILENAME_WINDOW"

    else:
        decision = "NO_REPORT_HISTORY"

    return {
        "account_id": account_id,
        "decision": decision,
        "window_start": incoming["window_start"],
        "window_end": incoming["window_end"],
        "verified": False,
        "comparisons": comparisons,
    }
