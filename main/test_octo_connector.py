from unittest.mock import patch, MagicMock
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, RequestFactory
from main.octo_connector import filename_ref, digest, upload_order_report

class ConnectorTests(SimpleTestCase):
    def test_marker(self):
        self.assertEqual(filename_ref("Orders_2026-12-01_2026-12-31_2026-12-31_12_54-12_59_5440976.csv"), "5440976")
        with self.assertRaises(ValueError):
            filename_ref("orders.csv")
    def test_digest(self):
        self.assertEqual(digest("abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
    def test_no_bearer(self):
        request = RequestFactory().post("/octo/api/v1/order-reports/", secure=True)
        self.assertEqual(upload_order_report(request).status_code, 401)
    @patch("main.octo_connector.OctoReportIntegration.objects")
    def test_invalid_token(self, manager):
        manager.select_related.return_value.filter.return_value.first.return_value = None
        request = RequestFactory().post("/octo/api/v1/order-reports/", secure=True, HTTP_AUTHORIZATION="Bearer "+"a"*43)
        self.assertEqual(upload_order_report(request).status_code, 401)
    @patch("main.octo_connector.import_marketplace_report")
    @patch("main.octo_connector.OctoReportSync.objects")
    @patch("main.octo_connector.authorized_account")
    @patch("main.octo_connector.OctoReportIntegration.objects")
    def test_wrong_report_account(self, manager, authorize, syncs, importer):
        connector = MagicMock(report_ref="111111")
        manager.select_related.return_value.filter.return_value.first.return_value = connector
        authorize.return_value = (MagicMock(), MagicMock())
        report = SimpleUploadedFile("Orders_2026-12-01_2026-12-31_2026-12-31_12_54-12_59_5440976.csv", b"test")
        request = RequestFactory().post("/octo/api/v1/order-reports/", {"report_file": report}, secure=True, HTTP_AUTHORIZATION="Bearer "+"a"*43)
        self.assertEqual(upload_order_report(request).status_code, 403)
        importer.assert_not_called()
    @patch("main.octo_connector.process_order_reports")
    @patch("main.octo_connector.preview_order_processing")
    @patch("main.octo_connector.import_marketplace_report")
    @patch("main.octo_connector.normalize_report_timestamp")
    @patch("main.octo_connector.OctoReportSync.objects")
    @patch("main.octo_connector.authorized_account")
    @patch("main.octo_connector.OctoReportIntegration.objects")
    def test_valid_upload(self, manager, authorize, syncs, normalize, importer, preview, processor):
        connector = MagicMock(report_ref="5440976")
        manager.select_related.return_value.filter.return_value.first.return_value = connector
        account, user = MagicMock(pk=1, marketplace="MEESHO"), MagicMock()
        authorize.return_value = (account, user)
        batch = MagicMock(pk=2, report_type="orders", status="completed")
        batch.processing_runs.filter.return_value.exists.return_value = False
        importer.return_value = batch
        preview.return_value = {"failed_rows": 0, "conflicting_rows": 0, "valid_rows": 1}
        report = SimpleUploadedFile("Orders_2026-12-01_2026-12-31_2026-12-31_12_54-12_59_5440976.csv", b"test")
        request = RequestFactory().post("/octo/api/v1/order-reports/", {"report_file": report}, secure=True, HTTP_AUTHORIZATION="Bearer "+"a"*43)
        self.assertEqual(upload_order_report(request).status_code, 201)
        self.assertIs(importer.call_args.kwargs["marketplace_account"], account)
        self.assertTrue(importer.call_args.kwargs["enforce_report_version"])
        self.assertTrue(importer.call_args.kwargs["orders_only"])
        processor.assert_called_once_with(account_id=1, batch_ids=[2], processed_by=user)
    def test_get_rejected(self):
        request = RequestFactory().get("/octo/api/v1/order-reports/", secure=True)
        self.assertEqual(upload_order_report(request).status_code, 405)
