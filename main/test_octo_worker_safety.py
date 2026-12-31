
from django.db import OperationalError
from django.test import TestCase

from main.test_octo_sync_engine import (
    OctoSyncEngineTests,
)

from main.models import (
    OctoSyncRun,
    OctoSyncLock,
)

from main.services.octo_sync_execution import (
    start_dispatched_report,
    start_sync_run,
)

from main.services.octo_sync_engine import (
    OctoSyncEngineError,
)

from main.services.octo_sync_retry import (
    fail_sync_run,
    classify_sync_error,
)

from main.services.octo_worker_errors import (
    classify_worker_error,
)


class OctoWorkerSafetyTests(TestCase):

    setUpTestData = classmethod(
        OctoSyncEngineTests.setUpTestData.__func__
    )

    make_capability = classmethod(
        OctoSyncEngineTests.make_capability.__func__
    )

    make_run = OctoSyncEngineTests.make_run
    start_run = OctoSyncEngineTests.start_run

    def test_database_contention_is_retryable(self):

        code = classify_worker_error(
            OperationalError("database is locked")
        )

        self.assertEqual(
            code,
            "DATABASE_TEMPORARILY_UNAVAILABLE",
        )

        category, retryable, message = (
            classify_sync_error(code)
        )

        self.assertTrue(retryable)

    def test_unknown_database_error_is_permanent(self):

        self.assertEqual(
            classify_worker_error(
                OperationalError("unknown database error")
            ),
            "PROCESSING_FAILED",
        )

    def test_unknown_processing_error_is_permanent(self):

        self.assertEqual(
            classify_worker_error(
                RuntimeError("processing error")
            ),
            "PROCESSING_FAILED",
        )

    def test_database_retry_preserves_lock(self):

        run = self.start_run()

        run = fail_sync_run(
            run_id=run.run_id,
            worker_id="test-worker",
            attempt=1,
            error_code="DATABASE_TEMPORARILY_UNAVAILABLE",
        )

        self.assertEqual(run.status, "retry_wait")
        self.assertIsNotNone(run.retry_at)

        self.assertTrue(
            OctoSyncLock.objects.filter(run=run).exists()
        )

    def test_unbound_report_worker_rejected(self):

        run, _ = self.make_run()

        with self.assertRaises(
            OctoSyncEngineError
        ) as context:

            start_dispatched_report(
                run_id=run.run_id,
                worker_id="worker-1",
            )

        self.assertEqual(
            context.exception.code,
            "REPORT_BINDING_MISSING",
        )

        run.refresh_from_db()

        self.assertEqual(run.status, "queued")
        self.assertEqual(run.attempt, 0)

    def test_old_dispatch_cannot_claim_job(self):

        run, _ = self.make_run()

        OctoSyncRun.objects.filter(
            pk=run.pk
        ).update(
            celery_task_id="new-worker"
        )

        with self.assertRaises(
            OctoSyncEngineError
        ) as context:

            start_sync_run(
                run_id=run.run_id,
                worker_id="old-worker",
            )

        self.assertEqual(
            context.exception.code,
            "DISPATCH_OWNERSHIP_MISMATCH",
        )

        run.refresh_from_db()

        self.assertEqual(run.status, "queued")
        self.assertEqual(run.attempt, 0)
