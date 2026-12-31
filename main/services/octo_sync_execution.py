
"""
OCTO synchronization execution state management.

Internal worker service.
No marketplace retrieval or automatic dispatch.
"""

from django.db import transaction
from django.utils import timezone

from main.models import (
    OctoSyncRun,
    OctoSyncLock,
    MarketplaceAccount,
)

from main.services.octo_sync_authorization import (
    validate_sync_capability,
)

from main.services.octo_sync_engine import (
    OctoSyncEngineError,
    lock_dataset,
)


def _get_locked_run(run_id):

    reference = (
        OctoSyncRun.objects
        .filter(run_id=run_id)
        .values(
            "capability__connection__account_id"
        )
        .first()
    )

    if not reference:
        raise OctoSyncEngineError("RUN_NOT_FOUND")

    account_id = reference[
        "capability__connection__account_id"
    ]

    MarketplaceAccount.objects.select_for_update().get(
        pk=account_id
    )

    run = (
        OctoSyncRun.objects
        .select_for_update()
        .select_related("capability__connection")
        .get(run_id=run_id)
    )

    return run


def _get_execution_lock(run):

    lock = (
        OctoSyncLock.objects
        .select_for_update()
        .filter(run=run)
        .first()
    )

    if not lock:
        raise OctoSyncEngineError(
            "EXECUTION_LOCK_MISSING"
        )

    if (
        lock.account_id
        != run.capability.connection.account_id
        or lock.dataset
        != lock_dataset(run.capability.dataset)
    ):
        raise OctoSyncEngineError(
            "EXECUTION_LOCK_MISMATCH"
        )

    return lock


def _audit(run, event_type, description):

    from main.services.octo_audit import record_sync_event

    return record_sync_event(
        run=run,
        event_type=event_type,
    )


def _validate_worker_id(worker_id):

    if (
        not isinstance(worker_id, str)
        or not worker_id.strip()
        or len(worker_id) > 255
    ):
        raise OctoSyncEngineError(
            "INVALID_WORKER_ID"
        )


def _validate_ownership(run, worker_id, attempt):

    _validate_worker_id(worker_id)

    if run.status != OctoSyncRun.Status.RUNNING:
        raise OctoSyncEngineError(
            "RUN_NOT_RUNNING"
        )

    if (
        run.celery_task_id != worker_id
        or run.attempt != attempt
    ):
        raise OctoSyncEngineError(
            "WORKER_OWNERSHIP_MISMATCH"
        )


@transaction.atomic
def start_sync_run(*, run_id, worker_id):

    _validate_worker_id(worker_id)

    run = _get_locked_run(run_id)

    if run.celery_task_id and run.celery_task_id != worker_id:
        raise OctoSyncEngineError(
            "DISPATCH_OWNERSHIP_MISMATCH"
        )


    if run.status != OctoSyncRun.Status.QUEUED:
        raise OctoSyncEngineError(
            "RUN_NOT_QUEUED"
        )

    if run.attempt >= run.max_attempts:
        raise OctoSyncEngineError(
            "MAX_ATTEMPTS_REACHED"
        )

    validate_sync_capability(
        run.capability_id,
        account_id=run.capability.connection.account_id,
        unattended=run.trigger == "scheduled",
    )

    lock = _get_execution_lock(run)

    now = timezone.now()

    run.status = OctoSyncRun.Status.RUNNING
    run.celery_task_id = worker_id
    run.attempt += 1
    run.started_at = now
    run.heartbeat_at = now
    run.retry_at = None

    run.save(update_fields=[
        "status",
        "celery_task_id",
        "attempt",
        "started_at",
        "heartbeat_at",
        "retry_at",
        "updated_at",
    ])

    lock.heartbeat_at = now
    lock.save(update_fields=["heartbeat_at"])

    _audit(
        run,
        "sync_run_started",
        "Synchronization execution started.",
    )

    return run


@transaction.atomic
def heartbeat_sync_run(*, run_id, worker_id, attempt):

    run = _get_locked_run(run_id)

    _validate_ownership(run, worker_id, attempt)

    validate_sync_capability(
        run.capability_id,
        account_id=run.capability.connection.account_id,
        unattended=run.trigger == "scheduled",
    )

    lock = _get_execution_lock(run)

    now = timezone.now()

    run.heartbeat_at = now

    run.save(update_fields=[
        "heartbeat_at",
        "updated_at",
    ])

    lock.heartbeat_at = now
    lock.save(update_fields=["heartbeat_at"])

    return run


@transaction.atomic
def cancel_queued_run(*, run_id):

    run = _get_locked_run(run_id)

    if run.status not in (
        OctoSyncRun.Status.QUEUED,
        OctoSyncRun.Status.RETRY_WAIT,
    ):
        raise OctoSyncEngineError(
            "RUN_CANNOT_BE_CANCELLED"
        )

    lock = _get_execution_lock(run)

    run.status = OctoSyncRun.Status.CANCELLED
    run.finished_at = timezone.now()
    run.retry_at = None

    run.save(update_fields=[
        "status",
        "finished_at",
        "retry_at",
        "updated_at",
    ])

    lock.delete()

    _audit(
        run,
        "sync_run_cancelled",
        "Pending synchronization job cancelled.",
    )

    return run


@transaction.atomic
def start_dispatched_report(*, run_id, worker_id):

    _validate_worker_id(worker_id)

    run = _get_locked_run(run_id)

    if not hasattr(run, "report_binding"):
        raise OctoSyncEngineError(
            "REPORT_BINDING_MISSING"
        )

    if run.trigger != "manual":
        raise OctoSyncEngineError(
            "REPORT_EXECUTION_NOT_SUPPORTED"
        )

    if (
        not run.celery_task_id
        or run.celery_task_id != worker_id
    ):
        raise OctoSyncEngineError(
            "DISPATCH_OWNERSHIP_MISMATCH"
        )

    return start_sync_run(
        run_id=run_id,
        worker_id=worker_id,
    )
