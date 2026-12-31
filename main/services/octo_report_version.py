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


def get_latest_order_report(account_id):
    """Return the latest dated, successfully stored order report."""

    return (
        MarketplaceImportBatch.objects.filter(
            marketplace_account_id=account_id,
            report_type="orders",
            status="completed",
            report_generated_at__isnull=False,
        )
        .order_by("-report_generated_at", "-pk")
        .first()
    )


def validate_order_report_version(
    account_id,
    report_generated_at,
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

    latest = get_latest_order_report(account_id)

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
