
"""
Database-backed tests for the OCTO synchronization engine.

All fixtures are isolated inside Django's test database.
No marketplace requests or Celery dispatch.
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import TestCase
from django.utils import timezone

from accounts.models import Profile

from main.models import (
    MarketplaceAccount,
    OctoMarketplaceConnection,
    OctoConnectionCapability,
    OctoSyncSchedule,
    OctoSyncRun,
    OctoSyncLock,
    OctoSyncCursor,
    OctoSyncError,
    OctoAuditEvent,
)

from main.services.octo_sync_authorization import (
    validate_sync_capability,
    OctoSyncAuthorizationError,
)

from main.services.octo_sync_engine import (
    create_sync_run,
    OctoSyncEngineError,
)

from main.services.octo_sync_execution import (
    start_sync_run,
    heartbeat_sync_run,
    cancel_queued_run,
)

from main.services.octo_sync_retry import (
    complete_sync_run,
    fail_sync_run,
    requeue_retry_run,
)

from main.services.octo_sync_cursor import (
    get_sync_window,
    advance_sync_cursor,
)

from main.services.octo_sync_recovery import (
    assess_sync_run,
    inspect_sync_recovery,
)

from main.services.octo_audit import (
    get_sync_audit_history,
)


class OctoSyncEngineTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        User = get_user_model()

        user = User.objects.create_user(
            username="octo_test_supplier",
            password=None,
            is_active=True,
        )

        seller, _ = Profile.objects.get_or_create(
            user=user
        )

        Profile.objects.filter(
            pk=seller.pk
        ).update(
            user_role="Supplier",
            is_active=True,
            is_approved=True,
        )

        cls.account = MarketplaceAccount.objects.create(
            seller=seller,
            marketplace="MEESHO",
            seller_account_id="OCTO-TEST-001",
            account_name="OCTO Test Account",
            is_active=True,
        )

        cls.other_account = (
            MarketplaceAccount.objects.create(
                seller=seller,
                marketplace="MEESHO",
                seller_account_id="OCTO-TEST-002",
                account_name="OCTO Other Account",
                is_active=True,
            )
        )

        now = timezone.now()

        cls.connection = (
            OctoMarketplaceConnection.objects.create(
                account=cls.account,
                method="api",
                status="authorized",
                is_enabled=True,
                authorized_at=now,
                expires_at=now + timedelta(days=1),
            )
        )

        cls.browser_connection = (
            OctoMarketplaceConnection.objects.create(
                account=cls.account,
                method="browser",
                status="authorized",
                is_enabled=True,
                authorized_at=now,
                expires_at=now + timedelta(days=1),
            )
        )

        cls.orders = cls.make_capability(
            cls.connection,
            "orders",
            True,
        )

        cls.order_status = cls.make_capability(
            cls.connection,
            "order_status",
            True,
        )

        cls.browser_orders = cls.make_capability(
            cls.browser_connection,
            "orders",
            False,
        )

        cls.inventory = cls.make_capability(
            cls.connection,
            "inventory",
            True,
        )

    @classmethod
    def make_capability(
        cls,
        connection,
        dataset,
        unattended,
    ):

        capability = (
            OctoConnectionCapability.objects.create(
                connection=connection,
                dataset=dataset,
                status="supported",
                is_enabled=True,
                supports_unattended=unattended,
            )
        )

        OctoSyncSchedule.objects.create(
            capability=capability,
            is_enabled=True,
            interval_seconds=300,
            max_attempts=3,
            retry_delay_seconds=300,
        )

        OctoSyncCursor.objects.create(
            capability=capability
        )

        return capability

    def make_run(
        self,
        capability=None,
        request_key="test-request",
        trigger="manual",
    ):

        capability = capability or self.orders

        return create_sync_run(
            account_id=self.account.pk,
            capability_id=capability.pk,
            request_key=request_key,
            trigger=trigger,
        )

    def start_run(self):

        run, _ = self.make_run()

        return start_sync_run(
            run_id=run.run_id,
            worker_id="test-worker",
        )

    def assert_engine_error(
        self,
        code,
        function,
    ):

        with self.assertRaises(
            OctoSyncEngineError
        ) as context:
            function()

        self.assertEqual(
            context.exception.code,
            code,
        )

    def test_01_authorized_capability(self):

        capability = validate_sync_capability(
            self.orders.pk,
            account_id=self.account.pk,
            unattended=True,
        )

        self.assertEqual(
            capability.pk,
            self.orders.pk,
        )

    def test_02_disabled_connection(self):

        OctoMarketplaceConnection.objects.filter(
            pk=self.connection.pk
        ).update(is_enabled=False)

        with self.assertRaises(
            OctoSyncAuthorizationError
        ) as context:
            self.make_run()

        self.assertEqual(
            context.exception.code,
            "CONNECTION_DISABLED",
        )

        self.assertEqual(
            OctoSyncRun.objects.count(),
            0,
        )

    def test_03_expired_authorization(self):

        OctoMarketplaceConnection.objects.filter(
            pk=self.connection.pk
        ).update(
            expires_at=timezone.now()
            - timedelta(seconds=1)
        )

        with self.assertRaises(
            OctoSyncAuthorizationError
        ) as context:
            self.make_run()

        self.assertEqual(
            context.exception.code,
            "MARKETPLACE_AUTHORIZATION_EXPIRED",
        )

    def test_04_cross_account_rejected(self):

        with self.assertRaises(
            OctoSyncAuthorizationError
        ) as context:

            create_sync_run(
                account_id=self.other_account.pk,
                capability_id=self.orders.pk,
                request_key="cross-account",
            )

        self.assertEqual(
            context.exception.code,
            "CAPABILITY_NOT_FOUND",
        )

    def test_05_create_persistent_job(self):

        run, created = self.make_run()

        self.assertTrue(created)
        self.assertEqual(run.status, "queued")

        self.assertTrue(
            OctoSyncLock.objects.filter(
                run=run,
                account=self.account,
                dataset="orders",
            ).exists()
        )

        self.assertTrue(
            OctoAuditEvent.objects.filter(
                account=self.account,
                event_type="sync_run_created",
                object_id=str(run.run_id),
            ).exists()
        )

    def test_06_duplicate_request(self):

        first, created = self.make_run()

        second, duplicate_created = (
            self.make_run()
        )

        self.assertTrue(created)
        self.assertFalse(duplicate_created)
        self.assertEqual(first.pk, second.pk)

        self.assertEqual(
            OctoSyncRun.objects.count(),
            1,
        )

        self.assertEqual(
            OctoSyncLock.objects.count(),
            1,
        )

    def test_07_cross_method_lock(self):

        self.make_run()

        self.assert_engine_error(
            "DATASET_ALREADY_LOCKED",
            lambda: self.make_run(
                capability=self.browser_orders,
                request_key="browser-request",
            ),
        )

    def test_08_related_dataset_lock(self):

        self.make_run()

        self.assert_engine_error(
            "DATASET_ALREADY_LOCKED",
            lambda: self.make_run(
                capability=self.order_status,
                request_key="status-request",
            ),
        )

    def test_09_independent_dataset_lock(self):

        self.make_run()

        run, created = self.make_run(
            capability=self.inventory,
            request_key="inventory-request",
        )

        self.assertTrue(created)
        self.assertEqual(run.status, "queued")

        self.assertEqual(
            OctoSyncLock.objects.count(),
            2,
        )

    def test_10_start_execution(self):

        run = self.start_run()

        self.assertEqual(run.status, "running")
        self.assertEqual(run.attempt, 1)
        self.assertEqual(
            run.celery_task_id,
            "test-worker",
        )

        self.assertIsNotNone(run.heartbeat_at)

    def test_11_worker_ownership(self):

        run = self.start_run()

        self.assert_engine_error(
            "WORKER_OWNERSHIP_MISMATCH",
            lambda: heartbeat_sync_run(
                run_id=run.run_id,
                worker_id="wrong-worker",
                attempt=1,
            ),
        )

    def test_12_stale_attempt(self):

        run = self.start_run()

        self.assert_engine_error(
            "WORKER_OWNERSHIP_MISMATCH",
            lambda: heartbeat_sync_run(
                run_id=run.run_id,
                worker_id="test-worker",
                attempt=0,
            ),
        )

    def test_13_heartbeat(self):

        run = self.start_run()

        previous = run.heartbeat_at

        updated = heartbeat_sync_run(
            run_id=run.run_id,
            worker_id="test-worker",
            attempt=1,
        )

        self.assertGreaterEqual(
            updated.heartbeat_at,
            previous,
        )

        lock = OctoSyncLock.objects.get(
            run=run
        )

        self.assertEqual(
            lock.heartbeat_at,
            updated.heartbeat_at,
        )

    def test_14_cancel_queued_job(self):

        run, _ = self.make_run()

        run = cancel_queued_run(
            run_id=run.run_id
        )

        self.assertEqual(
            run.status,
            "cancelled",
        )

        self.assertFalse(
            OctoSyncLock.objects.filter(
                run=run
            ).exists()
        )

    def test_15_running_cancel_rejected(self):

        run = self.start_run()

        self.assert_engine_error(
            "RUN_CANNOT_BE_CANCELLED",
            lambda: cancel_queued_run(
                run_id=run.run_id
            ),
        )

    def test_16_successful_completion(self):

        run = self.start_run()

        run = complete_sync_run(
            run_id=run.run_id,
            worker_id="test-worker",
            attempt=1,
            received=10,
            created=5,
            updated=3,
            skipped=2,
            failed=0,
        )

        self.assertEqual(
            run.status,
            "succeeded",
        )

        self.assertEqual(
            run.records_received,
            10,
        )

        self.assertFalse(
            OctoSyncLock.objects.filter(
                run=run
            ).exists()
        )

    def test_17_permanent_failure(self):

        run = self.start_run()

        run = fail_sync_run(
            run_id=run.run_id,
            worker_id="test-worker",
            attempt=1,
            error_code="INVALID_REPORT",
        )

        self.assertEqual(run.status, "failed")

        self.assertFalse(
            OctoSyncLock.objects.filter(
                run=run
            ).exists()
        )

        self.assertTrue(
            OctoSyncError.objects.filter(
                run=run,
                code="INVALID_REPORT",
            ).exists()
        )

    def test_18_retry_retains_lock(self):

        run = self.start_run()

        run = fail_sync_run(
            run_id=run.run_id,
            worker_id="test-worker",
            attempt=1,
            error_code="NETWORK_ERROR",
        )

        self.assertEqual(
            run.status,
            "retry_wait",
        )

        self.assertIsNotNone(run.retry_at)

        self.assertTrue(
            OctoSyncLock.objects.filter(
                run=run
            ).exists()
        )

    def test_19_retry_before_deadline(self):

        run = self.start_run()

        fail_sync_run(
            run_id=run.run_id,
            worker_id="test-worker",
            attempt=1,
            error_code="NETWORK_ERROR",
        )

        self.assert_engine_error(
            "RETRY_NOT_DUE",
            lambda: requeue_retry_run(
                run_id=run.run_id
            ),
        )

    def test_20_retry_requeue(self):

        run = self.start_run()

        fail_sync_run(
            run_id=run.run_id,
            worker_id="test-worker",
            attempt=1,
            error_code="NETWORK_ERROR",
        )

        OctoSyncRun.objects.filter(
            pk=run.pk
        ).update(
            retry_at=timezone.now()
            - timedelta(seconds=1)
        )

        run = requeue_retry_run(
            run_id=run.run_id
        )

        self.assertEqual(run.status, "queued")

        run = start_sync_run(
            run_id=run.run_id,
            worker_id="second-worker",
        )

        self.assertEqual(run.attempt, 2)

    def test_21_max_attempts(self):

        run = self.start_run()

        OctoSyncRun.objects.filter(
            pk=run.pk
        ).update(
            attempt=3,
            max_attempts=3,
        )

        run = fail_sync_run(
            run_id=run.run_id,
            worker_id="test-worker",
            attempt=3,
            error_code="NETWORK_ERROR",
        )

        self.assertEqual(run.status, "failed")

        self.assertFalse(
            OctoSyncLock.objects.filter(
                run=run
            ).exists()
        )

    def test_22_cursor_advancement(self):

        run = self.start_run()

        watermark = timezone.now()

        with transaction.atomic():

            cursor = advance_sync_cursor(
                run_id=run.run_id,
                worker_id="test-worker",
                attempt=1,
                expected_version=0,
                watermark=watermark,
                window_end=watermark,
            )

            complete_sync_run(
                run_id=run.run_id,
                worker_id="test-worker",
                attempt=1,
            )

        self.assertEqual(cursor.version, 1)
        self.assertEqual(
            cursor.watermark_at,
            watermark,
        )

    def test_23_cursor_version_conflict(self):

        run = self.start_run()

        now = timezone.now()

        self.assert_engine_error(
            "CURSOR_VERSION_CONFLICT",
            lambda: advance_sync_cursor(
                run_id=run.run_id,
                worker_id="test-worker",
                attempt=1,
                expected_version=99,
                watermark=now,
                window_end=now,
            ),
        )

    def test_24_cursor_rollback(self):

        run = self.start_run()

        now = timezone.now()

        with self.assertRaises(RuntimeError):

            with transaction.atomic():

                advance_sync_cursor(
                    run_id=run.run_id,
                    worker_id="test-worker",
                    attempt=1,
                    expected_version=0,
                    watermark=now,
                    window_end=now,
                )

                complete_sync_run(
                    run_id=run.run_id,
                    worker_id="test-worker",
                    attempt=1,
                )

                raise RuntimeError(
                    "Simulated processing rollback"
                )

        cursor = OctoSyncCursor.objects.get(
            capability=self.orders
        )

        self.assertEqual(cursor.version, 0)
        self.assertIsNone(cursor.watermark_at)

        run.refresh_from_db()

        self.assertEqual(run.status, "running")

        self.assertTrue(
            OctoSyncLock.objects.filter(
                run=run
            ).exists()
        )

        self.assertFalse(
            OctoAuditEvent.objects.filter(
                object_id=str(run.run_id),
                event_type__in=[
                    "sync_cursor_advanced",
                    "sync_run_succeeded",
                ],
            ).exists()
        )

    def test_25_stale_job_detection(self):

        run = self.start_run()

        OctoSyncRun.objects.filter(
            pk=run.pk
        ).update(
            heartbeat_at=timezone.now()
            - timedelta(minutes=20)
        )

        run.refresh_from_db()

        self.assertEqual(
            assess_sync_run(run),
            "RUNNING_STALE",
        )

        result = inspect_sync_recovery()

        self.assertEqual(
            result["counts"].get(
                "RUNNING_STALE"
            ),
            1,
        )

    def test_26_missing_lock_detection(self):

        run, _ = self.make_run()

        OctoSyncLock.objects.filter(
            run=run
        ).delete()

        self.assertEqual(
            assess_sync_run(run),
            "EXECUTION_LOCK_MISSING",
        )

    def test_27_audit_account_scope(self):

        run, _ = self.make_run()

        own_history = list(
            get_sync_audit_history(
                account_id=self.account.pk,
                run_id=run.run_id,
            )
        )

        other_history = list(
            get_sync_audit_history(
                account_id=self.other_account.pk,
                run_id=run.run_id,
            )
        )

        self.assertEqual(len(own_history), 1)
        self.assertEqual(other_history, [])

    def test_28_scheduled_browser_rejected(self):

        with self.assertRaises(
            OctoSyncAuthorizationError
        ) as context:

            self.make_run(
                capability=self.browser_orders,
                trigger="scheduled",
            )

        self.assertEqual(
            context.exception.code,
            "UNATTENDED_METHOD_NOT_SUPPORTED",
        )

    def test_29_disabled_schedule(self):

        OctoSyncSchedule.objects.filter(
            capability=self.orders
        ).update(is_enabled=False)

        self.assert_engine_error(
            "SCHEDULE_DISABLED",
            lambda: self.make_run(
                trigger="scheduled"
            ),
        )

    def test_30_incremental_overlap(self):

        now = timezone.now()

        watermark = now - timedelta(hours=2)

        OctoSyncCursor.objects.filter(
            capability=self.orders
        ).update(
            watermark_at=watermark,
            version=1,
        )

        window = get_sync_window(
            account_id=self.account.pk,
            capability_id=self.orders.pk,
            now=now,
        )

        self.assertEqual(
            window["start_at"],
            watermark - timedelta(days=1),
        )

        self.assertEqual(
            window["cursor_version"],
            1,
        )

        self.assertFalse(
            window["initial_sync"]
        )
