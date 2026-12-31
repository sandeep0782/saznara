
"""Conservative classification of worker failures."""

from django.db import OperationalError

from main.services.octo_sync_authorization import (
    OctoSyncAuthorizationError,
)


def classify_worker_error(error):

    if isinstance(error, OctoSyncAuthorizationError):
        return "AUTHORIZATION_FAILED"

    if isinstance(error, OperationalError):

        cause = error.__cause__

        sqlstate = (
            getattr(cause, "sqlstate", None)
            or getattr(cause, "pgcode", None)
        )

        if sqlstate in ("40001", "40P01", "55P03"):
            return "DATABASE_TEMPORARILY_UNAVAILABLE"

        message = str(error).lower()

        if (
            "database is locked" in message
            or "database table is locked" in message
        ):
            return "DATABASE_TEMPORARILY_UNAVAILABLE"

    return "PROCESSING_FAILED"
