
"""
OCTO interrupted synchronization inspection.

Read-only recovery assessment.
Does not release locks, modify jobs or dispatch tasks.
"""

from datetime import timedelta
from collections import Counter

from django.utils import timezone

from main.models import (
    OctoSyncRun,
    OctoSyncLock,
)

from main.services.octo_sync_engine import (
    lock_dataset,
)

from main.services.octo_sync_authorization import (
    validate_sync_capability,
    OctoSyncAuthorizationError,
)


ACTIVE_STATUSES = (
    OctoSyncRun.Status.QUEUED,
    OctoSyncRun.Status.RUNNING,
    OctoSyncRun.Status.RETRY_WAIT,
)

RUNNING_TIMEOUT_SECONDS = 900
QUEUED_TIMEOUT_SECONDS = 600


def assess_sync_run(
    run,
    *,
    now=None,
    running_timeout=RUNNING_TIMEOUT_SECONDS,
    queued_timeout=QUEUED_TIMEOUT_SECONDS,
):

    now = now or timezone.now()

    if (
        type(running_timeout) is not int
        or running_timeout < 60
        or type(queued_timeout) is not int
        or queued_timeout < 60
    ):
        raise ValueError("Invalid recovery timeout")

    if run.status not in ACTIVE_STATUSES:
        return "TERMINAL"

    lock = (
        OctoSyncLock.objects
        .filter(run_id=run.pk)
        .first()
    )

    if not lock:
        return "EXECUTION_LOCK_MISSING"

    if (
        lock.account_id
        != run.capability.connection.account_id
        or lock.dataset
        != lock_dataset(run.capability.dataset)
    ):
        return "EXECUTION_LOCK_MISMATCH"

    try:
        validate_sync_capability(
            run.capability_id,
            account_id=run.capability.connection.account_id,
            unattended=run.trigger == "scheduled",
        )

    except OctoSyncAuthorizationError:
        return "AUTHORIZATION_BLOCKED"

    if run.status == OctoSyncRun.Status.RUNNING:

        heartbeat = (
            run.heartbeat_at
            or run.started_at
            or run.requested_at
        )

        cutoff = now - timedelta(
            seconds=running_timeout
        )

        if heartbeat <= cutoff:
            return "RUNNING_STALE"

        return "RUNNING_HEALTHY"

    if run.attempt >= run.max_attempts:
        return "ATTEMPTS_EXHAUSTED"

    if run.status == OctoSyncRun.Status.QUEUED:

        queued_at = (
            run.heartbeat_at
            or run.requested_at
        )

        cutoff = now - timedelta(
            seconds=queued_timeout
        )

        if queued_at <= cutoff:
            return "QUEUED_STALE"

        return "QUEUED_HEALTHY"

    if run.status == OctoSyncRun.Status.RETRY_WAIT:

        if not run.retry_at:
            return "RETRY_DEADLINE_MISSING"

        if run.retry_at <= now:
            return "RETRY_DUE"

        return "RETRY_WAITING"

    return "UNKNOWN_STATE"


def inspect_sync_recovery(*, limit=500):

    if (
        type(limit) is not int
        or not 1 <= limit <= 5000
    ):
        raise ValueError("Invalid inspection limit")

    now = timezone.now()

    queryset = (
        OctoSyncRun.objects
        .filter(status__in=ACTIVE_STATUSES)
        .select_related(
            "capability__connection__account"
        )
        .order_by("requested_at", "pk")
    )

    total = queryset.count()

    counts = Counter()
    candidates = []

    healthy_states = {
        "RUNNING_HEALTHY",
        "QUEUED_HEALTHY",
        "RETRY_WAITING",
    }

    for run in queryset[:limit]:

        state = assess_sync_run(
            run,
            now=now,
        )

        counts[state] += 1

        if state not in healthy_states:

            candidates.append({
                "run_id": str(run.run_id),
                "account_id": (
                    run.capability.connection.account_id
                ),
                "dataset": run.capability.dataset,
                "status": run.status,
                "assessment": state,
                "attempt": run.attempt,
                "max_attempts": run.max_attempts,
            })

    return {
        "active_jobs": total,
        "inspected": sum(counts.values()),
        "truncated": total > limit,
        "counts": dict(counts),
        "candidates": candidates,
    }
