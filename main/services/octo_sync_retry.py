
"""
OCTO synchronization completion and retry management.

No automatic dispatch or marketplace retrieval.
"""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from main.models import (
    OctoSyncRun,
    OctoSyncError,
    OctoSyncSchedule,
)

from main.services.octo_sync_engine import (
    OctoSyncEngineError,
)

from main.services.octo_sync_authorization import (
    validate_sync_capability,
)

from main.services.octo_sync_execution import (
    _get_locked_run,
    _get_execution_lock,
    _validate_ownership,
    _audit,
)


ERROR_POLICY = {
    "DATABASE_TEMPORARILY_UNAVAILABLE": (
        "processing",
        True,
        "Temporary database contention. Processing will be retried.",
    ),

    "NETWORK_ERROR": (
        "network", True, "Marketplace network interruption."
    ),
    "RATE_LIMITED": (
        "rate_limit", True, "Marketplace rate limit reached."
    ),
    "REQUEST_TIMEOUT": (
        "timeout", True, "Marketplace request timed out."
    ),
    "AUTHORIZATION_FAILED": (
        "authorization", False, "Marketplace authorization failed."
    ),
    "INVALID_REPORT": (
        "validation", False, "Marketplace report validation failed."
    ),
    "PROCESSING_FAILED": (
        "processing", False, "Marketplace data processing failed."
    ),
    "UNKNOWN_ERROR": (
        "unknown", False, "Unclassified synchronization failure."
    ),
}


def classify_sync_error(code):

    if not isinstance(code, str):
        return ERROR_POLICY["UNKNOWN_ERROR"]

    return ERROR_POLICY.get(
        code,
        ERROR_POLICY["UNKNOWN_ERROR"],
    )


def calculate_retry_delay(
    *,
    base_delay,
    attempt,
    minimum_delay=0,
):

    if (
        type(base_delay) is not int
        or base_delay < 60
        or type(attempt) is not int
        or not 1 <= attempt <= 10
        or type(minimum_delay) is not int
        or minimum_delay < 0
    ):
        raise OctoSyncEngineError(
            "INVALID_RETRY_CONFIGURATION"
        )

    delay = base_delay * (2 ** (attempt - 1))

    return max(
        min(delay, 3600),
        minimum_delay,
    )


def validate_record_counts(
    *,
    received,
    created,
    updated,
    skipped,
    failed,
):

    values = [
        received,
        created,
        updated,
        skipped,
        failed,
    ]

    if any(
        type(value) is not int
        or value < 0
        or value > 2147483647
        for value in values
    ):
        raise OctoSyncEngineError(
            "INVALID_RECORD_COUNTS"
        )

    if created + updated + skipped + failed != received:
        raise OctoSyncEngineError(
            "RECORD_COUNT_MISMATCH"
        )

    if failed:
        raise OctoSyncEngineError(
            "FAILED_RECORDS_PRESENT"
        )


@transaction.atomic
def complete_sync_run(
    *,
    run_id,
    worker_id,
    attempt,
    received=0,
    created=0,
    updated=0,
    skipped=0,
    failed=0,
):

    validate_record_counts(
        received=received,
        created=created,
        updated=updated,
        skipped=skipped,
        failed=failed,
    )

    run = _get_locked_run(run_id)

    _validate_ownership(
        run,
        worker_id,
        attempt,
    )

    validate_sync_capability(
        run.capability_id,
        account_id=run.capability.connection.account_id,
        unattended=run.trigger == "scheduled",
    )

    lock = _get_execution_lock(run)

    now = timezone.now()

    run.status = OctoSyncRun.Status.SUCCEEDED

    run.records_received = received
    run.records_created = created
    run.records_updated = updated
    run.records_skipped = skipped
    run.records_failed = failed

    run.finished_at = now
    run.heartbeat_at = now
    run.retry_at = None

    run.save(update_fields=[
        "status",
        "records_received",
        "records_created",
        "records_updated",
        "records_skipped",
        "records_failed",
        "finished_at",
        "heartbeat_at",
        "retry_at",
        "updated_at",
    ])

    lock.delete()

    _audit(
        run,
        "sync_run_succeeded",
        "Synchronization execution completed.",
    )

    return run


@transaction.atomic
def fail_sync_run(
    *,
    run_id,
    worker_id,
    attempt,
    error_code,
    minimum_retry_delay=0,
):

    run = _get_locked_run(run_id)

    _validate_ownership(
        run,
        worker_id,
        attempt,
    )

    lock = _get_execution_lock(run)

    if (
        not isinstance(error_code, str)
        or error_code not in ERROR_POLICY
    ):
        error_code = "UNKNOWN_ERROR"

    category, retryable, message = (
        classify_sync_error(error_code)
    )

    now = timezone.now()

    should_retry = (
        retryable
        and run.attempt < run.max_attempts
    )

    OctoSyncError.objects.create(
        run=run,
        category=category,
        code=error_code,
        message=message,
        attempt=run.attempt,
        is_retryable=retryable,
    )

    if should_retry:

        schedule = (
            OctoSyncSchedule.objects
            .filter(capability_id=run.capability_id)
            .first()
        )

        base_delay = (
            schedule.retry_delay_seconds
            if schedule else 300
        )

        delay = calculate_retry_delay(
            base_delay=base_delay,
            attempt=run.attempt,
            minimum_delay=minimum_retry_delay,
        )

        run.status = OctoSyncRun.Status.RETRY_WAIT

        run.retry_at = now + timedelta(
            seconds=delay
        )

        run.finished_at = None
        run.heartbeat_at = now

        lock.heartbeat_at = now
        lock.save(update_fields=["heartbeat_at"])

        event = "sync_run_retry_wait"
        description = "Synchronization retry scheduled."

    else:

        run.status = OctoSyncRun.Status.FAILED

        run.finished_at = now
        run.retry_at = None
        run.heartbeat_at = now

        lock.delete()

        event = "sync_run_failed"
        description = "Synchronization execution failed."

    run.save(update_fields=[
        "status",
        "finished_at",
        "retry_at",
        "heartbeat_at",
        "updated_at",
    ])

    _audit(
        run,
        event,
        description,
    )

    return run


@transaction.atomic
def requeue_retry_run(*, run_id):

    run = _get_locked_run(run_id)

    if run.status != OctoSyncRun.Status.RETRY_WAIT:
        raise OctoSyncEngineError(
            "RUN_NOT_WAITING_FOR_RETRY"
        )

    if (
        not run.retry_at
        or run.retry_at > timezone.now()
    ):
        raise OctoSyncEngineError(
            "RETRY_NOT_DUE"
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

    if run.trigger == "scheduled":

        if not OctoSyncSchedule.objects.filter(
            capability_id=run.capability_id,
            is_enabled=True,
        ).exists():
            raise OctoSyncEngineError(
                "SCHEDULE_DISABLED"
            )

    lock = _get_execution_lock(run)

    now = timezone.now()

    run.status = OctoSyncRun.Status.QUEUED
    run.retry_at = None
    run.celery_task_id = ""
    run.heartbeat_at = now

    run.save(update_fields=[
        "status",
        "retry_at",
        "celery_task_id",
        "heartbeat_at",
        "updated_at",
    ])

    lock.heartbeat_at = now
    lock.save(update_fields=["heartbeat_at"])

    _audit(
        run,
        "sync_run_requeued",
        "Synchronization job queued for another attempt.",
    )

    return run
