
"""
OCTO incremental synchronization cursor management.

Cursor advancement must occur within the same
transaction as successful marketplace processing.
"""

from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone

from main.models import (
    OctoConnectionCapability,
    OctoSyncCursor,
    OctoSyncRun,
)

from main.services.octo_sync_engine import (
    OctoSyncEngineError,
)

from main.services.octo_sync_execution import (
    _get_locked_run,
    _get_execution_lock,
    _validate_ownership,
    _audit,
)

from main.services.octo_sync_authorization import (
    validate_sync_capability,
)


OVERLAP_SECONDS = {
    "orders": 86400,
    "order_status": 172800,
    "returns": 259200,
    "rto": 259200,
    "settlements": 604800,
    "inventory": 3600,
    "catalog": 86400,
    "shipments": 172800,
    "claims": 604800,
}


def get_overlap_seconds(dataset):

    if dataset not in OVERLAP_SECONDS:
        raise OctoSyncEngineError(
            "UNKNOWN_DATASET"
        )

    return OVERLAP_SECONDS[dataset]


def validate_watermark(watermark, *, now=None):

    now = now or timezone.now()

    if (
        not isinstance(watermark, datetime)
        or timezone.is_naive(watermark)
    ):
        raise OctoSyncEngineError(
            "INVALID_WATERMARK"
        )

    if watermark > now:
        raise OctoSyncEngineError(
            "FUTURE_WATERMARK"
        )

    return watermark


def get_sync_window(
    *,
    account_id,
    capability_id,
    initial_start=None,
    now=None,
):

    now = now or timezone.now()

    capability = (
        OctoConnectionCapability.objects
        .filter(
            pk=capability_id,
            connection__account_id=account_id,
        )
        .first()
    )

    if not capability:
        raise OctoSyncEngineError(
            "CAPABILITY_NOT_FOUND"
        )

    cursor = (
        OctoSyncCursor.objects
        .filter(capability_id=capability_id)
        .first()
    )

    if not cursor:
        raise OctoSyncEngineError(
            "CURSOR_NOT_FOUND"
        )

    overlap = get_overlap_seconds(
        capability.dataset
    )

    if cursor.watermark_at:

        validate_watermark(
            cursor.watermark_at,
            now=now,
        )

        start = (
            cursor.watermark_at
            - timedelta(seconds=overlap)
        )

    else:

        if initial_start is None:
            raise OctoSyncEngineError(
                "INITIAL_SYNC_START_REQUIRED"
            )

        start = validate_watermark(
            initial_start,
            now=now,
        )

    return {
        "start_at": start,
        "end_at": now,
        "cursor_version": cursor.version,
        "watermark_at": cursor.watermark_at,
        "overlap_seconds": overlap,
        "initial_sync": cursor.watermark_at is None,
    }


def advance_sync_cursor(
    *,
    run_id,
    worker_id,
    attempt,
    expected_version,
    watermark,
    window_end,
):

    # The caller must already own a transaction
    # containing the corresponding processing work.
    if not transaction.get_connection().in_atomic_block:
        raise OctoSyncEngineError(
            "PROCESSING_TRANSACTION_REQUIRED"
        )

    now = timezone.now()

    validate_watermark(watermark, now=now)
    validate_watermark(window_end, now=now)

    if watermark > window_end:
        raise OctoSyncEngineError(
            "WATERMARK_OUTSIDE_WINDOW"
        )

    if (
        type(expected_version) is not int
        or expected_version < 0
    ):
        raise OctoSyncEngineError(
            "INVALID_CURSOR_VERSION"
        )

    run = _get_locked_run(run_id)

    _validate_ownership(
        run,
        worker_id,
        attempt,
    )

    _get_execution_lock(run)

    validate_sync_capability(
        run.capability_id,
        account_id=run.capability.connection.account_id,
        unattended=run.trigger == "scheduled",
    )

    cursor = (
        OctoSyncCursor.objects
        .select_for_update()
        .filter(capability_id=run.capability_id)
        .first()
    )

    if not cursor:
        raise OctoSyncEngineError(
            "CURSOR_NOT_FOUND"
        )

    if cursor.version != expected_version:
        raise OctoSyncEngineError(
            "CURSOR_VERSION_CONFLICT"
        )

    if (
        cursor.watermark_at
        and watermark < cursor.watermark_at
    ):
        raise OctoSyncEngineError(
            "CURSOR_REGRESSION_BLOCKED"
        )

    cursor.watermark_at = watermark
    cursor.last_success_at = now
    cursor.version += 1

    cursor.save(update_fields=[
        "watermark_at",
        "last_success_at",
        "version",
        "updated_at",
    ])

    _audit(
        run,
        "sync_cursor_advanced",
        "Synchronization checkpoint advanced.",
    )

    return cursor
