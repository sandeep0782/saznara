"""OCTO marketplace order report version validation."""

from datetime import datetime
from zoneinfo import ZoneInfo

from django.utils import timezone

from main.models import MarketplaceImportBatch


REPORT_TIMEZONE = ZoneInfo("Asia/Kolkata")


class ReportVersionError(ValueError):
    """Invalid, outdated or conflicting report version."""


def normalize_report_timestamp(value):
    """Normalize a report generation timestamp."""

    if not isinstance(value, datetime):
        raise ReportVersionError(
            "Report generation date and time are required."
        )

    if timezone.is_naive(value):
        value = timezone.make_aware(
            value,
            REPORT_TIMEZONE,
        )

    if value > timezone.now():
        raise ReportVersionError(
            "Report generation date cannot be in the future."
        )

    return value


def format_report_timestamp(value):
    if value is None:
        return "Unknown"

    return timezone.localtime(
        value,
        REPORT_TIMEZONE,
    ).strftime("%d %b %Y, %I:%M:%S %p IST")


def get_latest_order_report(account_id, period_start=None, period_end=None):
    """Return the latest dated, successfully stored order report."""

    from django.db.models import Q

    reports = MarketplaceImportBatch.objects.filter(
        marketplace_account_id=account_id,
        report_type="orders",
        status="completed",
        report_generated_at__isnull=False,
    )
    if period_start is not None and period_end is not None:
        reports = reports.filter(
            Q(period_start__isnull=True) | Q(period_end__isnull=True)
            | Q(period_start__lte=period_end, period_end__gte=period_start)
        )
    return reports.order_by("-report_generated_at", "-pk").first()


def validate_order_report_version(
    account_id,
    report_generated_at,
    *,
    meesho_filename=None,
    period_start=None,
    period_end=None,
):
    """Validate an incoming report against its account history.

    The caller must authorize the marketplace account and
    serialize this check with the report storage transaction.
    """

    generated_at = normalize_report_timestamp(
        report_generated_at
    )

    unknown_versions = MarketplaceImportBatch.objects.filter(
        marketplace_account_id=account_id,
        report_type="orders",
        status="completed",
        report_generated_at__isnull=True,
    )

    if unknown_versions.exists():
        raise ReportVersionError(
            "This marketplace account contains historical order "
            "reports with unknown generation dates. "
            "Complete the historical version review before "
            "uploading another report."
        )

    if period_start is not None and period_end is not None:
        if period_start > period_end:
            raise ReportVersionError("Invalid report period.")
        latest = get_latest_order_report(account_id, period_start, period_end)
    else:
        latest = get_latest_order_report(account_id)

    if meesho_filename is not None:
        from main.services.octo_intraday_version import (
            assess_meesho_report_version,
        )

        try:
            assessment = assess_meesho_report_version(
                account_id=account_id,
                filename=meesho_filename,
                **({"period_aware": True} if period_start is not None
                   and period_end is not None else {}),
            )
        except ValueError as exc:
            raise ReportVersionError(str(exc)) from exc

        if generated_at != assessment["window_end"]:
            raise ReportVersionError(
                "Report version does not match its filename time window."
            )

        decision = assessment["decision"]

        if decision == "OLDER_REPORT":
            raise ReportVersionError(
                "Outdated Order Report. Upload a newer Meesho report."
            )

        if decision == "AMBIGUOUS_REPORT_VERSION":
            raise ReportVersionError(
                "Overlapping Meesho report time windows require review."
            )

        if decision not in {
            "NO_REPORT_HISTORY",
            "NEWER_FILENAME_WINDOW",
        }:
            raise ReportVersionError(
                "Historical Meesho report versions require review."
            )

        if (
            latest is not None
            and assessment["window_start"] <= latest.report_generated_at
        ):
            raise ReportVersionError(
                "Incoming window overlaps the latest accepted report version."
            )

    if latest is None:
        return generated_at

    latest_at = latest.report_generated_at

    if generated_at < latest_at:
        raise ReportVersionError(
            "Outdated Order Report. "
            f"Incoming version: "
            f"{format_report_timestamp(generated_at)}. "
            f"Latest accepted version: "
            f"{format_report_timestamp(latest_at)}. "
            "Please upload a newer report."
        )

    if generated_at == latest_at:
        raise ReportVersionError(
            "Report version conflict. "
            "A report with this generation timestamp "
            "already exists for this marketplace account."
        )

    return generated_at
