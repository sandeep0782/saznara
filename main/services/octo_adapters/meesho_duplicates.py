
"""
Account-scoped Meesho duplicate report resolution.

Read-only assessment.
Does not import, process or modify marketplace orders.

Caller must authorize account access.
"""

from dataclasses import dataclass

from main.models import MarketplaceImportBatch

from main.services.octo_adapters.base import (
    OctoAdapterError,
)

from main.services.octo_adapters.meesho_reports import (
    get_meesho_account,
    inspect_archived_report,
)

from main.services.octo_raw_import import (
    calculate_file_checksum,
    validate_report_file,
    MAX_FILE_SIZE,
)


@dataclass(frozen=True, slots=True)
class DuplicateResolution:

    batch_id: int
    assessment: str
    code: str
    http_status: int


DUPLICATE_POLICY = {

    "ALREADY_PROCESSED": (
        "already_processed",
        200,
    ),

    "RETRY_CANDIDATE": (
        "duplicate_recovery_required",
        409,
    ),

    "READY_FOR_PROCESSING": (
        "duplicate_processing_required",
        409,
    ),

    "PROCESSING_ALREADY_STARTED": (
        "duplicate_processing_in_progress",
        409,
    ),

    "REPORT_IMPORT_INCOMPLETE": (
        "duplicate_import_incomplete",
        409,
    ),

    "HISTORICAL_REPORT_REVIEW_REQUIRED": (
        "duplicate_historical_review",
        409,
    ),

    "HISTORICAL_VERSION_REVIEW_REQUIRED": (
        "duplicate_version_review",
        409,
    ),

    "REPORT_VERSION_UNKNOWN": (
        "duplicate_version_unknown",
        409,
    ),

    "UNSUPPORTED_REPORT_TYPE": (
        "duplicate_report_type_conflict",
        409,
    ),

    "LATEST_REPORT_NOT_AVAILABLE": (
        "duplicate_version_review",
        409,
    ),

}


def resolve_duplicate_report(
    *,
    account_id,
    uploaded_file,
    report_generated_at,
    period_start,
    period_end,
):

    account = get_meesho_account(account_id)

    position = uploaded_file.tell()

    try:

        uploaded_file.seek(0)

        content = uploaded_file.read(
            MAX_FILE_SIZE + 1
        )

        validate_report_file(
            uploaded_file.name,
            content,
        )

        checksum = calculate_file_checksum(
            content
        )

    finally:

        uploaded_file.seek(position)

    batch = (
        MarketplaceImportBatch.objects
        .filter(
            marketplace_account_id=account.pk,
            file_checksum=checksum,
        )
        .first()
    )

    if batch is None:

        raise OctoAdapterError(
            "DUPLICATE_BATCH_NOT_FOUND"
        )

    if (
        batch.report_generated_at != report_generated_at
        or batch.period_start != period_start
        or batch.period_end != period_end
    ):

        return DuplicateResolution(
            batch_id=batch.pk,
            assessment="REPORT_METADATA_CONFLICT",
            code="duplicate_metadata_conflict",
            http_status=409,
        )

    assessment = inspect_archived_report(
        account_id=account.pk,
        batch_id=batch.pk,
    )

    if assessment == "ALREADY_PROCESSED":

        from main.services.octo_archive_integrity import (
            inspect_archive,
        )

        integrity = inspect_archive(
            account_id=account.pk,
            batch_id=batch.pk,
        )

        if integrity.status != "ARCHIVE_HEALTHY":

            return DuplicateResolution(
                batch_id=batch.pk,
                assessment=integrity.status,
                code="duplicate_archive_integrity_required",
                http_status=409,
            )

    response = DUPLICATE_POLICY.get(assessment)

    if response is None:

        raise OctoAdapterError(
            "UNKNOWN_DUPLICATE_ASSESSMENT"
        )

    response_code, http_status = response

    return DuplicateResolution(
        batch_id=batch.pk,
        assessment=assessment,
        code=response_code,
        http_status=http_status,
    )
