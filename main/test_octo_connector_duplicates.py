
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import json

from django.core.files.uploadedfile import (
    SimpleUploadedFile,
)
from django.test import SimpleTestCase, RequestFactory

from main.octo_connector import upload_order_report

from main.services.octo_raw_import import (
    DuplicateReportError,
)


RESOLVER = (
    "main.services.octo_adapters."
    "meesho_duplicates.resolve_duplicate_report"
)


class ConnectorDuplicateTests(SimpleTestCase):

    def execute_duplicate(
        self,
        *,
        assessment,
        code,
        http_status,
        batch_id=2,
        resolver_failure=False,
        report_ref="5440976",
    ):

        with (
            patch(
                "main.octo_connector."
                "OctoReportIntegration.objects"
            ) as integrations,
            patch(
                "main.octo_connector.authorized_account"
            ) as authorize,
            patch(
                "main.octo_connector.OctoReportSync.objects"
            ) as syncs,
            patch(
                "main.octo_connector.import_marketplace_report"
            ) as importer,
            patch(
                "main.octo_connector.process_order_reports"
            ) as processor,
            patch(
                "main.octo_connector.preview_order_processing"
            ) as preview,
            patch(RESOLVER) as resolver,
        ):

            integration = MagicMock(
                report_ref=report_ref
            )

            integrations.select_related.return_value.filter.return_value.first.return_value = integration

            account = MagicMock(
                pk=1,
                marketplace="MEESHO",
            )

            user = MagicMock()

            authorize.return_value = (
                account,
                user,
            )

            sync = MagicMock()

            syncs.create.return_value = sync

            importer.side_effect = DuplicateReportError(
                "Duplicate report"
            )

            resolver.return_value = SimpleNamespace(
                assessment=assessment,
                code=code,
                http_status=http_status,
                batch_id=batch_id,
            )

            if resolver_failure:

                resolver.side_effect = RuntimeError(
                    "Simulated resolver failure"
                )

            report = SimpleUploadedFile(
                "Orders_2026-12-01_2026-12-31_"
                "2026-12-31_12_54-12_59_5440976.csv",
                b"test",
            )

            request = RequestFactory().post(
                "/octo/api/v1/order-reports/",
                {"report_file": report},
                secure=True,
                HTTP_AUTHORIZATION="Bearer " + "a" * 43,
            )

            response = upload_order_report(request)

            processor.assert_not_called()
            preview.assert_not_called()

            if report_ref == "5440976":

                resolver.assert_called_once()

                arguments = resolver.call_args.kwargs

                self.assertEqual(
                    arguments["account_id"],
                    1,
                )

                imported = importer.call_args.kwargs

                for field in (
                    "report_generated_at",
                    "period_start",
                    "period_end",
                ):

                    self.assertEqual(
                        arguments[field],
                        imported[field],
                    )

            else:

                resolver.assert_not_called()
                importer.assert_not_called()

            return (
                response.status_code,
                json.loads(response.content),
                sync,
            )


    def test_healthy_duplicate(self):

        status, data, sync = self.execute_duplicate(
            assessment="ALREADY_PROCESSED",
            code="already_processed",
            http_status=200,
        )

        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "duplicate")
        self.assertEqual(data["code"], "already_processed")
        self.assertEqual(data["batch_id"], 2)
        self.assertEqual(sync.batch_id, 2)


    def test_missing_archive(self):

        status, data, sync = self.execute_duplicate(
            assessment="ORIGINAL_FILE_MISSING",
            code="duplicate_archive_integrity_required",
            http_status=409,
        )

        self.assertEqual(status, 409)
        self.assertEqual(data["status"], "rejected")


    def test_corrupted_archive(self):

        status, data, sync = self.execute_duplicate(
            assessment="CHECKSUM_MISMATCH",
            code="duplicate_archive_integrity_required",
            http_status=409,
        )

        self.assertEqual(status, 409)
        self.assertEqual(data["status"], "rejected")


    def test_metadata_conflict(self):

        status, data, sync = self.execute_duplicate(
            assessment="METADATA_CONFLICT",
            code="duplicate_metadata_conflict",
            http_status=409,
        )

        self.assertEqual(status, 409)
        self.assertEqual(data["status"], "rejected")


    def test_recovery_required(self):

        status, data, sync = self.execute_duplicate(
            assessment="RECOVERY_REQUIRED",
            code="duplicate_recovery_required",
            http_status=409,
        )

        self.assertEqual(status, 409)
        self.assertEqual(data["status"], "rejected")


    def test_resolver_failure(self):

        with self.assertLogs(
            "main.octo_connector",
            level="ERROR",
        ):

            status, data, sync = self.execute_duplicate(
                assessment="UNKNOWN",
                code="unknown",
                http_status=409,
                resolver_failure=True,
            )

        self.assertEqual(status, 500)
        self.assertEqual(data["status"], "failed")
        self.assertEqual(
            data["code"],
            "duplicate_resolution_failed",
        )


    def test_missing_batch_cannot_succeed(self):

        status, data, sync = self.execute_duplicate(
            assessment="ALREADY_PROCESSED",
            code="already_processed",
            http_status=200,
            batch_id=None,
        )

        self.assertEqual(status, 409)
        self.assertEqual(data["status"], "rejected")


    def test_wrong_report_account(self):

        status, data, sync = self.execute_duplicate(
            assessment="ALREADY_PROCESSED",
            code="already_processed",
            http_status=200,
            report_ref="111111",
        )

        self.assertEqual(status, 403)
