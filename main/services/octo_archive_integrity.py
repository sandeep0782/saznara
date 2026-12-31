
"""
OCTO universal archive integrity inspection.

Read-only service for all marketplace report archives.
Does not modify reports, orders or original files.

Caller must authorize account access.
"""

from dataclasses import dataclass
import hashlib
import hmac

from main.models import (
    MarketplaceImportBatch,
    MarketplaceRawData,
)

from main.services.octo_raw_import import (
    MAX_FILE_SIZE,
)


class OctoArchiveError(Exception):

    def __init__(self, code):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class ArchiveIntegrityResult:

    batch_id: int
    account_id: int
    status: str
    file_available: bool | None
    checksum_verified: bool
    size_verified: bool
    expected_rows: int
    available_rows: int
    processing_completed: bool
    issues: tuple[str, ...]


def inspect_archive(
    *,
    account_id,
    batch_id,
):

    batch = (
        MarketplaceImportBatch.objects
        .filter(
            pk=batch_id,
            marketplace_account_id=account_id,
        )
        .first()
    )

    if batch is None:

        raise OctoArchiveError(
            "ARCHIVE_NOT_FOUND"
        )

    available_rows = (
        MarketplaceRawData.objects
        .filter(import_batch_id=batch.pk)
        .count()
    )

    processing_completed = (
        batch.processing_runs
        .filter(status="completed")
        .exists()
    )

    issues = []

    file_available = None
    checksum_verified = False
    size_verified = False

    try:

        if not batch.original_file.name:

            file_available = False

        else:

            file_available = (
                batch.original_file.storage.exists(
                    batch.original_file.name
                )
            )

        if not file_available:

            issues.append(
                "ORIGINAL_FILE_MISSING"
            )

        else:

            with batch.original_file.open("rb") as archived:

                content = archived.read(
                    MAX_FILE_SIZE + 1
                )

            if len(content) > MAX_FILE_SIZE:

                issues.append(
                    "ARCHIVE_SIZE_LIMIT_EXCEEDED"
                )

            else:

                size_verified = (
                    len(content) == batch.file_size
                )

                if not size_verified:

                    issues.append(
                        "FILE_SIZE_MISMATCH"
                    )

                if not batch.file_checksum:

                    issues.append(
                        "CHECKSUM_UNAVAILABLE"
                    )

                else:

                    actual_checksum = (
                        hashlib.sha256(content)
                        .hexdigest()
                    )

                    checksum_verified = (
                        hmac.compare_digest(
                            actual_checksum,
                            batch.file_checksum,
                        )
                    )

                    if not checksum_verified:

                        issues.append(
                            "CHECKSUM_MISMATCH"
                        )

    except FileNotFoundError:

        file_available = False

        issues.append(
            "ORIGINAL_FILE_MISSING"
        )

    except Exception:

        issues.append(
            "ARCHIVE_UNREADABLE"
        )

    if available_rows != batch.total_rows:

        issues.append(
            "RAW_ROW_COUNT_MISMATCH"
        )

    return ArchiveIntegrityResult(
        batch_id=batch.pk,
        account_id=batch.marketplace_account_id,
        status=(
            issues[0]
            if issues
            else "ARCHIVE_HEALTHY"
        ),
        file_available=file_available,
        checksum_verified=checksum_verified,
        size_verified=size_verified,
        expected_rows=batch.total_rows,
        available_rows=available_rows,
        processing_completed=processing_completed,
        issues=tuple(issues),
    )


def inspect_account_archives(
    *,
    account_id,
    limit=100,
):

    if (
        type(limit) is not int
        or not 1 <= limit <= 1000
    ):

        raise OctoArchiveError(
            "INVALID_ARCHIVE_LIMIT"
        )

    queryset = (
        MarketplaceImportBatch.objects
        .filter(
            marketplace_account_id=account_id
        )
        .order_by("-pk")
    )

    total = queryset.count()

    results = [
        inspect_archive(
            account_id=account_id,
            batch_id=batch_id,
        )
        for batch_id in queryset.values_list(
            "pk",
            flat=True,
        )[:limit]
    ]

    counts = {}

    for result in results:

        counts[result.status] = (
            counts.get(result.status, 0) + 1
        )

    return {
        "account_id": account_id,
        "total_archives": total,
        "inspected": len(results),
        "truncated": total > len(results),
        "counts": counts,
        "results": results,
    }
