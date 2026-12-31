
"""
Centralized OCTO operational audit logging.

Internal service with predefined event descriptions.
"""

from django.db import transaction

from main.models import (
    OctoAuditEvent,
    OctoSyncRun,
)


SYNC_EVENTS = {
    "sync_run_created":
        "Synchronization job queued.",

    "sync_run_started":
        "Synchronization execution started.",

    "sync_run_succeeded":
        "Synchronization execution completed.",

    "sync_run_failed":
        "Synchronization execution failed.",

    "sync_run_retry_wait":
        "Synchronization retry scheduled.",

    "sync_run_requeued":
        "Synchronization job queued for another attempt.",

    "sync_run_cancelled":
        "Pending synchronization job cancelled.",

    "sync_run_interrupted":
        "Interrupted synchronization execution detected.",

    "sync_run_recovered":
        "Interrupted synchronization execution recovered.",

    "sync_cursor_advanced":
        "Synchronization checkpoint advanced.",
}


class OctoAuditError(Exception):

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def get_event_description(event_type):

    if (
        not isinstance(event_type, str)
        or event_type not in SYNC_EVENTS
    ):
        raise OctoAuditError(
            "UNKNOWN_AUDIT_EVENT"
        )

    return SYNC_EVENTS[event_type]


def record_sync_event(
    *,
    run,
    event_type,
):

    if not transaction.get_connection().in_atomic_block:
        raise OctoAuditError(
            "AUDIT_TRANSACTION_REQUIRED"
        )

    description = get_event_description(
        event_type
    )

    if (
        not isinstance(run, OctoSyncRun)
        or not run.pk
    ):
        raise OctoAuditError(
            "INVALID_SYNC_RUN"
        )

    reference = (
        OctoSyncRun.objects
        .filter(
            pk=run.pk,
            run_id=run.run_id,
        )
        .values(
            "capability__connection__account_id"
        )
        .first()
    )

    if not reference:
        raise OctoAuditError(
            "SYNC_RUN_NOT_FOUND"
        )

    return OctoAuditEvent.objects.create(
        account_id=reference[
            "capability__connection__account_id"
        ],
        event_type=event_type,
        object_type="OctoSyncRun",
        object_id=str(run.run_id),
        description=description,
    )


def get_sync_audit_history(
    *,
    account_id,
    run_id,
    limit=100,
):

    if (
        type(limit) is not int
        or not 1 <= limit <= 1000
    ):
        raise OctoAuditError(
            "INVALID_AUDIT_LIMIT"
        )

    return (
        OctoAuditEvent.objects
        .filter(
            account_id=account_id,
            object_type="OctoSyncRun",
            object_id=str(run_id),
        )
        .order_by("-created_at", "-pk")
        [:limit]
    )
