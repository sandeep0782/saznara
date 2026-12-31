
import csv
import io
from datetime import timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TransactionTestCase
from django.utils import timezone

from main.models import (
    MarketplaceImportBatch,
    MarketplaceOrder,
    MarketplaceOrderItem,
    MarketplaceOrderObservation,
    MarketplaceProcessingRun,
    OctoSyncLock,
    OctoSyncReportBinding,
)

from main.test_octo_sync_engine import (
    OctoSyncEngineTests as EngineFixtures,
)

from main.services.octo_processors.meesho import (
    REQUIRED_HEADERS,
)

from main.services.octo_raw_import import (
    import_marketplace_report,
)

from main.services.octo_sync_report_binding import (
    create_report_recovery_job,
)

from main.services.octo_report_dispatcher import (
    reserve_dispatch,
)

from main.services.octo_sync_execution import (
    start_dispatched_report,
)

from main.services.octo_report_execution import (
    execute_bound_report,
)

from main.services.octo_sync_engine import (
    OctoSyncEngineError,
)


class OctoReportExecutionTests(TransactionTestCase):

    make_capability = classmethod(
        EngineFixtures.make_capability.__func__
    )

    def setUp(self):

        EngineFixtures.setUpTestData.__func__(
            type(self)
        )

        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)

        storage = FileSystemStorage(
            location=self.directory.name
        )

        field = MarketplaceImportBatch._meta.get_field(
            "original_file"
        )

        storage_patch = patch.object(
            field,
            "storage",
            storage,
        )

        storage_patch.start()
        self.addCleanup(storage_patch.stop)

    def import_report(self):

        generated = timezone.now() - timedelta(minutes=1)

        order_date = (
            generated - timedelta(days=1)
        ).date()

        buffer = io.StringIO()
        writer = csv.writer(buffer)

        writer.writerow(REQUIRED_HEADERS)

        writer.writerow([
            "SHIPPED",
            "OCTO-TEST-ORDER-001",
            "TEST-CATALOG-001",
            order_date.isoformat(),
            "TEST",
            "Gujarat",
            "Synthetic Test Saree",
            "OCTO-TEST-SKU-001",
            "Free Size",
            "1",
            "999.00",
            "899.00",
            "TEST-PACKET-001",
        ])

        uploaded = SimpleUploadedFile(
            "octo_synthetic_orders.csv",
            buffer.getvalue().encode("utf-8"),
            content_type="text/csv",
        )

        return import_marketplace_report(
            marketplace_account=self.account,
            uploaded_file=uploaded,
            uploaded_by=self.account.seller.user,
            report_type="orders",
            orders_only=True,
            period_start=order_date,
            period_end=generated.date(),
            report_generated_at=generated,
            report_version_source="manual",
            enforce_report_version=True,
        )

    def make_bound_run(self):

        batch = self.import_report()

        run, created = create_report_recovery_job(
            account_id=self.account.pk,
            capability_id=self.browser_orders.pk,
            batch_id=batch.pk,
        )

        self.assertTrue(created)

        return batch, run

    def start_bound_run(self):

        batch, run = self.make_bound_run()

        worker_id = reserve_dispatch(run.run_id)

        self.assertIsNotNone(worker_id)

        run = start_dispatched_report(
            run_id=run.run_id,
            worker_id=worker_id,
        )

        return batch, run, worker_id

    def test_01_real_report_processing(self):

        batch, run, worker_id = self.start_bound_run()

        result = execute_bound_report(
            run_id=run.run_id,
            worker_id=worker_id,
            attempt=run.attempt,
        )

        self.assertEqual(result["status"], "processed")
        self.assertEqual(result["created"], 1)

        run.refresh_from_db()

        self.assertEqual(run.status, "succeeded")
        self.assertEqual(run.records_created, 1)

        self.assertEqual(
            MarketplaceOrder.objects.count(), 1
        )

        self.assertEqual(
            MarketplaceOrderItem.objects.count(), 1
        )

        self.assertEqual(
            MarketplaceOrderObservation.objects.count(), 1
        )

        self.assertTrue(
            batch.processing_runs.filter(
                status="completed"
            ).exists()
        )

        self.assertFalse(
            OctoSyncLock.objects.filter(run=run).exists()
        )

    def test_02_duplicate_binding(self):

        batch, first = self.make_bound_run()

        second, created = create_report_recovery_job(
            account_id=self.account.pk,
            capability_id=self.browser_orders.pk,
            batch_id=batch.pk,
        )

        self.assertFalse(created)
        self.assertEqual(first.pk, second.pk)

        self.assertEqual(
            OctoSyncReportBinding.objects.count(), 1
        )

    def test_03_processing_rollback(self):

        batch, run, worker_id = self.start_bound_run()

        with patch(
            "main.services.octo_report_execution."
            "complete_sync_run",
            side_effect=RuntimeError("Simulated failure"),
        ):

            with self.assertRaises(RuntimeError):

                execute_bound_report(
                    run_id=run.run_id,
                    worker_id=worker_id,
                    attempt=run.attempt,
                )

        self.assertEqual(
            MarketplaceOrder.objects.count(), 0
        )

        self.assertEqual(
            MarketplaceOrderItem.objects.count(), 0
        )

        self.assertEqual(
            MarketplaceOrderObservation.objects.count(), 0
        )

        self.assertEqual(
            MarketplaceProcessingRun.objects.count(), 0
        )

        run.refresh_from_db()

        self.assertEqual(run.status, "running")

        self.assertTrue(
            OctoSyncLock.objects.filter(run=run).exists()
        )

    def test_04_stale_worker_rejected(self):

        batch, run = self.make_bound_run()

        worker_id = reserve_dispatch(run.run_id)

        with self.assertRaises(OctoSyncEngineError):

            start_dispatched_report(
                run_id=run.run_id,
                worker_id="incorrect-worker",
            )

        run.refresh_from_db()

        self.assertEqual(run.status, "queued")
        self.assertEqual(run.attempt, 0)
        self.assertEqual(run.celery_task_id, worker_id)

    def test_05_duplicate_execution_rejected(self):

        batch, run, worker_id = self.start_bound_run()

        execute_bound_report(
            run_id=run.run_id,
            worker_id=worker_id,
            attempt=run.attempt,
        )

        with self.assertRaises(OctoSyncEngineError):

            execute_bound_report(
                run_id=run.run_id,
                worker_id=worker_id,
                attempt=run.attempt,
            )

        self.assertEqual(
            MarketplaceOrder.objects.count(), 1
        )

        self.assertEqual(
            MarketplaceOrderItem.objects.count(), 1
        )


    def test_same_day_report_version_validation(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo

        from main.services.octo_report_version import (
            validate_order_report_version,
            ReportVersionError,
        )

        from main.models import MarketplaceImportBatch

        ist = ZoneInfo("Asia/Kolkata")

        morning = datetime(
            2026, 12, 29, 10, 0, tzinfo=ist
        )

        afternoon = datetime(
            2026, 12, 29, 15, 0, tzinfo=ist
        )

        batch = self.import_report()

        MarketplaceImportBatch.objects.filter(
            pk=batch.pk
        ).update(
            report_generated_at=morning
        )

        result = validate_order_report_version(
            account_id=self.account.pk,
            report_generated_at=afternoon,
        )

        self.assertEqual(result, afternoon)

        with self.assertRaises(ReportVersionError):
            validate_order_report_version(
                account_id=self.account.pk,
                report_generated_at=morning,
            )

        with self.assertRaises(ReportVersionError):
            validate_order_report_version(
                account_id=self.account.pk,
                report_generated_at=morning-timedelta(hours=1),
            )


    def test_completed_duplicate_upload_preflight(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from main.models import MarketplaceAccount, MarketplaceImportBatch
        from main.services.octo_raw_import import (
            calculate_file_checksum,
            find_completed_order_report_duplicate,
        )

        content = b"duplicate-preflight-test"

        batch = MarketplaceImportBatch.objects.create(
            marketplace_account=self.account,
            report_type="orders",
            file_name="original.csv",
            file_size=len(content),
            file_checksum=calculate_file_checksum(content),
            status="completed",
        )

        upload = SimpleUploadedFile("renamed.csv", content)

        self.assertEqual(
            find_completed_order_report_duplicate(self.account, upload),
            batch,
        )

        self.assertEqual(upload.tell(), 0)

        other = MarketplaceAccount.objects.create(
            seller=self.account.seller,
            marketplace=self.account.marketplace,
            seller_account_id="duplicate-preflight-other",
        )

        self.assertIsNone(
            find_completed_order_report_duplicate(other, upload)
        )

        different = SimpleUploadedFile(
            "original.csv",
            b"X" + content[1:],
        )

        self.assertIsNone(
            find_completed_order_report_duplicate(
                self.account, different
            )
        )

        batch.status = "processing"
        batch.save(update_fields=["status"])

        self.assertIsNone(
            find_completed_order_report_duplicate(self.account, upload)
        )
