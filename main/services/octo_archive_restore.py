
"""
Verified OCTO archive restoration.

Internal service for authorized callers.
Supports local filesystem storage only.

Never creates orders, import batches or raw rows.
Never overwrites an existing archive.
"""

import hashlib
import hmac
import os
import tempfile

from pathlib import Path

from django.core.files.storage import FileSystemStorage
from django.db import transaction

from main.models import (
    MarketplaceAccount,
    MarketplaceImportBatch,
)

from main.services.octo_archive_integrity import (
    inspect_archive,
    OctoArchiveError,
)

from main.services.octo_raw_import import (
    MAX_FILE_SIZE,
)


def verify_original_content(batch, content):

    if not isinstance(content, bytes):

        raise OctoArchiveError(
            "INVALID_ARCHIVE_CONTENT"
        )

    if len(content) > MAX_FILE_SIZE:

        raise OctoArchiveError(
            "ARCHIVE_SIZE_LIMIT_EXCEEDED"
        )

    if not batch.file_checksum:

        raise OctoArchiveError(
            "CHECKSUM_UNAVAILABLE"
        )

    if len(content) != batch.file_size:

        raise OctoArchiveError(
            "FILE_SIZE_MISMATCH"
        )

    checksum = hashlib.sha256(
        content
    ).hexdigest()

    if not hmac.compare_digest(
        checksum,
        batch.file_checksum,
    ):

        raise OctoArchiveError(
            "CHECKSUM_MISMATCH"
        )

    return True


def publish_without_overwrite(
    *,
    destination,
    content,
):

    destination = Path(destination)

    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
        mode=0o700,
    )

    temporary_path = None

    try:

        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=destination.parent,
            prefix=".octo_restore_",
            delete=False,
        ) as temporary:

            temporary_path = Path(
                temporary.name
            )

            temporary.write(content)
            temporary.flush()

            os.fsync(
                temporary.fileno()
            )

        os.link(
            temporary_path,
            destination,
        )

    except FileExistsError:

        raise OctoArchiveError(
            "ARCHIVE_ALREADY_EXISTS"
        )

    except OSError:

        raise OctoArchiveError(
            "ARCHIVE_STORAGE_WRITE_FAILED"
        )

    finally:

        if temporary_path is not None:

            temporary_path.unlink(
                missing_ok=True
            )


def restore_original_archive(
    *,
    account_id,
    batch_id,
    uploaded_file,
):

    if transaction.get_connection().in_atomic_block:

        raise OctoArchiveError(
            "INDEPENDENT_RESTORE_REQUIRED"
        )

    position = uploaded_file.tell()

    try:

        uploaded_file.seek(0)

        content = uploaded_file.read(
            MAX_FILE_SIZE + 1
        )

    finally:

        uploaded_file.seek(position)

    with transaction.atomic():

        account = (
            MarketplaceAccount.objects
            .select_for_update()
            .filter(
                pk=account_id,
                is_active=True,
            )
            .first()
        )

        if account is None:

            raise OctoArchiveError(
                "ACCOUNT_NOT_AVAILABLE"
            )

        batch = (
            MarketplaceImportBatch.objects
            .select_for_update()
            .filter(
                pk=batch_id,
                marketplace_account_id=account.pk,
            )
            .first()
        )

        if batch is None:

            raise OctoArchiveError(
                "ARCHIVE_NOT_FOUND"
            )

        if batch.status != "completed":

            raise OctoArchiveError(
                "REPORT_IMPORT_INCOMPLETE"
            )

        verify_original_content(
            batch,
            content,
        )

        integrity = inspect_archive(
            account_id=account.pk,
            batch_id=batch.pk,
        )

        if integrity.status == "ARCHIVE_HEALTHY":

            return "ALREADY_HEALTHY"

        if integrity.issues != (
            "ORIGINAL_FILE_MISSING",
        ):

            raise OctoArchiveError(
                "ARCHIVE_MANUAL_REVIEW_REQUIRED"
            )

        if not batch.original_file.name:

            raise OctoArchiveError(
                "ARCHIVE_REFERENCE_MISSING"
            )

        storage = batch.original_file.storage

        if not isinstance(
            storage,
            FileSystemStorage,
        ):

            raise OctoArchiveError(
                "RESTORE_STORAGE_NOT_SUPPORTED"
            )

        root = Path(
            storage.location
        ).resolve()

        destination = Path(
            storage.path(
                batch.original_file.name
            )
        ).resolve()

        if not destination.is_relative_to(root):

            raise OctoArchiveError(
                "INVALID_ARCHIVE_PATH"
            )

        publish_without_overwrite(
            destination=destination,
            content=content,
        )

        result = inspect_archive(
            account_id=account.pk,
            batch_id=batch.pk,
        )

        if result.status != "ARCHIVE_HEALTHY":

            raise OctoArchiveError(
                "RESTORED_ARCHIVE_REVIEW_REQUIRED"
            )

        return "ARCHIVE_RESTORED"
