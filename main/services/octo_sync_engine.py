
"""
OCTO persistent synchronization engine.

Internal job creation only.
No marketplace retrieval or Celery dispatch.
"""

import hashlib
import json

from django.db import IntegrityError, transaction

from main.models import (
    OctoSyncRun,
    OctoSyncLock,
    OctoSyncSchedule,
    MarketplaceAccount,
)

from main.services.octo_sync_authorization import (
    validate_sync_capability,
)


class OctoSyncEngineError(Exception):

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def build_idempotency_key(
    *,
    account_id,
    capability_id,
    request_key,
):
    if (
        not isinstance(request_key, str)
        or not request_key.strip()
        or len(request_key) > 255
    ):
        raise OctoSyncEngineError(
            "INVALID_REQUEST_KEY"
        )

    payload = json.dumps(
        [
            str(account_id),
            str(capability_id),
            request_key,
        ],
        separators=(",", ":"),
    )

    return hashlib.sha256(
        payload.encode("utf-8")
    ).hexdigest()


def lock_dataset(dataset):
    # Related datasets can modify the same order records.
    if dataset in (
        "orders",
        "order_status",
        "shipments",
    ):
        return "orders"

    if dataset in ("returns", "rto"):
        return "returns"

    return dataset


def create_sync_run(
    *,
    account_id,
    capability_id,
    request_key,
    trigger="manual",
):

    if trigger not in OctoSyncRun.Trigger.values:
        raise OctoSyncEngineError(
            "INVALID_TRIGGER"
        )

    unattended = trigger == "scheduled"

    key = build_idempotency_key(
        account_id=account_id,
        capability_id=capability_id,
        request_key=request_key,
    )

    try:
        with transaction.atomic():

            account = (
                MarketplaceAccount.objects
                .select_for_update()
                .filter(pk=account_id)
                .first()
            )

            if account is None:
                raise OctoSyncEngineError(
                    "ACCOUNT_NOT_FOUND"
                )

            capability = validate_sync_capability(
                capability_id,
                account_id=account_id,
                unattended=unattended,
            )

            existing = (
                OctoSyncRun.objects
                .filter(
                    idempotency_key=key,
                    capability_id=capability_id,
                    capability__connection__account_id=account_id,
                )
                .first()
            )

            if existing:
                if existing.trigger != trigger:
                    raise OctoSyncEngineError(
                        "REQUEST_TRIGGER_MISMATCH"
                    )

                return existing, False

            dataset = lock_dataset(
                capability.dataset
            )

            if OctoSyncLock.objects.filter(
                account_id=account_id,
                dataset=dataset,
            ).exists():

                raise OctoSyncEngineError(
                    "DATASET_ALREADY_LOCKED"
                )

            schedule = (
                OctoSyncSchedule.objects
                .filter(capability=capability)
                .first()
            )

            if unattended and (
                not schedule
                or not schedule.is_enabled
            ):
                raise OctoSyncEngineError(
                    "SCHEDULE_DISABLED"
                )

            max_attempts = (
                schedule.max_attempts
                if schedule else 3
            )

            run = OctoSyncRun.objects.create(
                capability=capability,
                trigger=trigger,
                status=OctoSyncRun.Status.QUEUED,
                idempotency_key=key,
                max_attempts=max_attempts,
            )

            OctoSyncLock.objects.create(
                account_id=account_id,
                dataset=dataset,
                run=run,
            )

            from main.services.octo_audit import record_sync_event

            record_sync_event(
                run=run,
                event_type="sync_run_created",
            )

            return run, True

    except IntegrityError as exc:
        raise OctoSyncEngineError(
            "SYNC_INTEGRITY_CONFLICT"
        ) from exc
