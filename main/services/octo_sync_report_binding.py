
"""
Persistent archived report recovery job binding.

Internal service for authorized callers.
Does not dispatch workers or process marketplace data.
"""

from django.db import transaction

from main.models import (
    MarketplaceAccount,
    MarketplaceImportBatch,
    OctoSyncReportBinding,
)

from main.services.octo_sync_engine import (
    create_sync_run,
    OctoSyncEngineError,
)

from main.services.octo_sync_authorization import (
    validate_sync_capability,
)

from main.services.octo_adapters.meesho_reports import (
    inspect_archived_report,
)

from main.services.octo_archive_integrity import (
    inspect_archive,
)


RECOVERABLE_ASSESSMENTS = {
    "RETRY_CANDIDATE",
    "READY_FOR_PROCESSING",
}


@transaction.atomic
def create_report_recovery_job(
    *,
    account_id,
    capability_id,
    batch_id,
    retry_request_key=None,
):

    account = (
        MarketplaceAccount.objects
        .select_for_update()
        .filter(
            pk=account_id,
            marketplace="MEESHO",
            is_active=True,
        )
        .first()
    )

    if account is None:
        raise OctoSyncEngineError(
            "MEESHO_ACCOUNT_NOT_AVAILABLE"
        )

    capability = validate_sync_capability(
        capability_id,
        account_id=account.pk,
        unattended=False,
    )

    if capability.dataset != "orders":
        raise OctoSyncEngineError(
            "RECOVERY_DATASET_NOT_SUPPORTED"
        )

    if capability.connection.method not in (
        "manual",
        "browser",
    ):
        raise OctoSyncEngineError(
            "RECOVERY_METHOD_NOT_SUPPORTED"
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
        raise OctoSyncEngineError(
            "REPORT_NOT_FOUND"
        )

    assessment = inspect_archived_report(
        account_id=account.pk,
        batch_id=batch.pk,
    )

    if assessment not in RECOVERABLE_ASSESSMENTS:
        raise OctoSyncEngineError(
            assessment
        )

    integrity = inspect_archive(
        account_id=account.pk,
        batch_id=batch.pk,
    )

    if integrity.status != "ARCHIVE_HEALTHY":
        raise OctoSyncEngineError(
            "REPORT_ARCHIVE_INTEGRITY_REQUIRED"
        )

    request_key = (
        f"archived-report-recovery:"
        f"{batch.pk}:{batch.file_checksum}"
    )

    if retry_request_key is not None:

        if (
            not isinstance(retry_request_key, str)
            or not retry_request_key.strip()
            or len(retry_request_key) > 64
        ):
            raise OctoSyncEngineError(
                "INVALID_RECOVERY_REQUEST_KEY"
            )

        from hashlib import sha256

        retry_digest = sha256(
            retry_request_key.encode("utf-8")
        ).hexdigest()

        request_key += f":retry:{retry_digest}"

    run, created = create_sync_run(
        account_id=account.pk,
        capability_id=capability.pk,
        request_key=request_key,
        trigger="manual",
    )

    if not created:

        binding = (
            OctoSyncReportBinding.objects
            .filter(run=run)
            .first()
        )

        if (
            binding is None
            or binding.import_batch_id != batch.pk
            or binding.file_checksum != batch.file_checksum
        ):
            raise OctoSyncEngineError(
                "REPORT_BINDING_CONFLICT"
            )

        return run, False

    binding = OctoSyncReportBinding(
        run=run,
        import_batch=batch,
        file_checksum=batch.file_checksum,
    )

    binding.full_clean()
    binding.save()

    return run, True
