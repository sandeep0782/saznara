
"""Dispatch persistent OCTO report recovery jobs."""

import logging
from datetime import timedelta
from uuid import uuid4

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from main.models import OctoSyncRun

from main.services.octo_sync_execution import (
    _get_locked_run,
    _get_execution_lock,
)

from main.services.octo_sync_authorization import (
    validate_sync_capability,
)

from main.services.octo_sync_retry import (
    requeue_retry_run,
)


logger = logging.getLogger(__name__)

DISPATCH_RETRY_SECONDS = 120


@transaction.atomic
def reserve_dispatch(run_id):

    run = _get_locked_run(run_id)

    if run.status != "queued":
        return None

    if run.trigger != "manual":
        return None

    if not hasattr(run, "report_binding"):
        return None

    if run.attempt >= run.max_attempts:
        return None

    account_id = run.capability.connection.account_id

    validate_sync_capability(
        run.capability_id,
        account_id=account_id,
        unattended=False,
    )

    _get_execution_lock(run)

    cutoff = timezone.now() - timedelta(
        seconds=DISPATCH_RETRY_SECONDS
    )

    if run.celery_task_id and run.updated_at > cutoff:
        return None

    task_id = str(uuid4())

    run.celery_task_id = task_id

    run.save(
        update_fields=[
            "celery_task_id",
            "updated_at",
        ]
    )

    return task_id


def dispatch_report_jobs(*, limit=25):

    from main.tasks import octo_execute_report

    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("INVALID_DISPATCH_LIMIT")

    now = timezone.now()

    result = {
        "requeued": 0,
        "dispatched": 0,
        "skipped": 0,
        "errors": 0,
    }

    retry_ids = list(
        OctoSyncRun.objects.filter(
            status="retry_wait",
            trigger="manual",
            retry_at__lte=now,
            report_binding__isnull=False,
        )
        .order_by("retry_at")
        .values_list("run_id", flat=True)[:limit]
    )

    for run_id in retry_ids:

        try:

            requeue_retry_run(run_id=run_id)

            result["requeued"] += 1

        except Exception:

            logger.exception(
                "OCTO retry requeue failed"
            )

            result["errors"] += 1

    cutoff = now - timedelta(
        seconds=DISPATCH_RETRY_SECONDS
    )

    queued_ids = list(
        OctoSyncRun.objects.filter(
            status="queued",
            trigger="manual",
            report_binding__isnull=False,
        )
        .filter(
            Q(celery_task_id="")
            | Q(updated_at__lte=cutoff)
        )
        .order_by("requested_at")
        .values_list("run_id", flat=True)[:limit]
    )

    for run_id in queued_ids:

        try:

            task_id = reserve_dispatch(run_id)

            if task_id is None:

                result["skipped"] += 1
                continue

            octo_execute_report.apply_async(
                args=[str(run_id)],
                task_id=task_id,
                queue="octo",
            )

            result["dispatched"] += 1

        except Exception:

            logger.exception(
                "OCTO report dispatch failed"
            )

            result["errors"] += 1

    return result
