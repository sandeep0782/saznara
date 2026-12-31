
"""Transactional execution of explicitly bound OCTO reports."""

from django.db import transaction

from main.models import OctoSyncReportBinding

from main.services.octo_sync_engine import (
    OctoSyncEngineError,
)

from main.services.octo_sync_execution import (
    _get_locked_run,
    _get_execution_lock,
    _validate_ownership,
)

from main.services.octo_sync_authorization import (
    validate_sync_capability,
)

from main.services.octo_sync_retry import (
    complete_sync_run,
)

from main.services.octo_archive_integrity import (
    inspect_archive,
)

from main.services.octo_adapters.meesho_reports import (
    inspect_archived_report,
)

from main.services.octo_order_processing import (
    process_order_reports,
)


@transaction.atomic
def execute_bound_report(
    *,
    run_id,
    worker_id,
    attempt,
):

    run = _get_locked_run(run_id)

    _validate_ownership(
        run,
        worker_id,
        attempt,
    )

    _get_execution_lock(run)

    account = run.capability.connection.account

    capability = validate_sync_capability(
        run.capability_id,
        account_id=account.pk,
        unattended=False,
    )

    if (
        account.marketplace != "MEESHO"
        or capability.dataset != "orders"
        or capability.connection.method not in (
            "manual", "browser"
        )
        or run.trigger != "manual"
    ):
        raise OctoSyncEngineError(
            "REPORT_EXECUTION_NOT_SUPPORTED"
        )

    binding = (
        OctoSyncReportBinding.objects
        .select_for_update()
        .select_related("import_batch")
        .filter(run=run)
        .first()
    )

    if binding is None:
        raise OctoSyncEngineError(
            "REPORT_BINDING_MISSING"
        )

    batch = binding.import_batch

    binding.full_clean()

    if (
        batch.marketplace_account_id != account.pk
        or batch.file_checksum != binding.file_checksum
    ):
        raise OctoSyncEngineError(
            "REPORT_BINDING_CONFLICT"
        )

    integrity = inspect_archive(
        account_id=account.pk,
        batch_id=batch.pk,
    )

    if integrity.status != "ARCHIVE_HEALTHY":
        raise OctoSyncEngineError(
            "REPORT_ARCHIVE_INTEGRITY_REQUIRED"
        )

    assessment = inspect_archived_report(
        account_id=account.pk,
        batch_id=batch.pk,
    )

    if assessment == "ALREADY_PROCESSED":

        complete_sync_run(
            run_id=run_id,
            worker_id=worker_id,
            attempt=attempt,
            received=0,
            created=0,
            updated=0,
            skipped=0,
            failed=0,
        )

        return {
            "status": "already_processed",
            "batch_id": batch.pk,
        }

    if assessment not in (
        "READY_FOR_PROCESSING",
        "RETRY_CANDIDATE",
    ):
        raise OctoSyncEngineError(assessment)

    result = process_order_reports(
        account_id=account.pk,
        batch_ids=[batch.pk],
        processed_by=account.seller.user,
    )

    if not batch.processing_runs.filter(
        status="completed"
    ).exists():
        raise OctoSyncEngineError(
            "PROCESSING_COMPLETION_NOT_VERIFIED"
        )

    # The processor returns sparse event counters.
    created = result.get("created_items", 0)
    updated = result.get("updated_items", 0)
    unchanged = result.get("unchanged_items", 0)
    already_processed = result.get("already_processed", 0)

    skipped = unchanged + already_processed

    received = result["validated_rows"]

    if received != created + updated + skipped:
        raise OctoSyncEngineError(
            "PROCESSING_COUNT_MISMATCH"
        )

    complete_sync_run(
        run_id=run_id,
        worker_id=worker_id,
        attempt=attempt,
        received=received,
        created=created,
        updated=updated,
        skipped=skipped,
        failed=0,
    )

    return {
        "status": "processed",
        "batch_id": batch.pk,
        "created": created,
        "updated": updated,
        "unchanged": unchanged,
    }
