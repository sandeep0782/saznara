import json
from types import SimpleNamespace
from unittest.mock import patch
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.core.exceptions import PermissionDenied
from main.octo_direct_preview import octo_direct_order_preview


@override_settings(DEBUG=True, ALLOWED_HOSTS=["127.0.0.1"])
class DirectPreviewViewTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.account = SimpleNamespace(pk=1, marketplace="MEESHO", seller_account_id="test-seller")
        self.payload = {"marketplace": "MEESHO", "seller_account_id": "test-seller",
                        "observed_tab": "Shipped", "orders": [
                            {"marketplace_order_item_id": "test-1", "seller_sku": "test",
                             "quantity": 1, "size": "Free Size"}
                        ]}
        module = "main.octo_direct_preview."
        self.integration = self._mock(module + "OctoReportIntegration")
        self.integration.objects.select_related.return_value.filter.return_value.first.return_value = object()
        self.auth = self._mock(module + "authorized_account")
        self.auth.return_value = (self.account, object())
        self.items = self._mock(module + "MarketplaceOrderItem")
        self.items.objects.filter.return_value.values.return_value = []

    def _mock(self, name):
        p = patch(name)
        m = p.start()
        self.addCleanup(p.stop)
        return m

    def request(self, **kwargs):
        options = {
            "HTTP_HOST": "127.0.0.1:8000", "REMOTE_ADDR": "127.0.0.1",
            "HTTP_AUTHORIZATION": "Bearer " + "A" * 43,
            "HTTP_X_OCTO_PREVIEW": "read-only-v1",
        }
        options.update(kwargs)
        return self.factory.post("/octo/api/v1/direct-order-preview/",
                                 json.dumps(self.payload),
                                 content_type="application/json", **options)

    def test_success_is_account_scoped_and_aggregate_only(self):
        response = octo_direct_order_preview(self.request())
        self.assertEqual(response.status_code, 200)
        result = json.loads(response.content)
        self.assertEqual(result["not_found"], 1)
        self.assertEqual(result["order_records_written"], 0)
        self.assertNotIn("test-1", response.content.decode())
        self.items.objects.filter.assert_called_once_with(
            order__marketplace_account_id=1,
            marketplace_order_item_id__in=["test-1"],
        )

    @override_settings(DEBUG=False)
    def test_production_disabled(self):
        self.assertEqual(octo_direct_order_preview(self.request()).status_code, 403)
        self.integration.objects.select_related.assert_not_called()

    def test_nonlocal_rejected(self):
        self.assertEqual(octo_direct_order_preview(self.request(REMOTE_ADDR="192.0.2.1")).status_code, 403)
        self.integration.objects.select_related.assert_not_called()

    def test_no_token(self):
        self.assertEqual(octo_direct_order_preview(self.request(HTTP_AUTHORIZATION="")).status_code, 401)
        self.items.objects.filter.assert_not_called()

    def test_missing_confirmation_header(self):
        self.assertEqual(octo_direct_order_preview(self.request(HTTP_X_OCTO_PREVIEW="")).status_code, 403)
        self.items.objects.filter.assert_not_called()

    def test_revoked_pair(self):
        self.integration.objects.select_related.return_value.filter.return_value.first.return_value = None
        self.assertEqual(octo_direct_order_preview(self.request()).status_code, 401)
        self.items.objects.filter.assert_not_called()

    def test_account_permission_denied(self):
        self.auth.side_effect = PermissionDenied
        self.assertEqual(octo_direct_order_preview(self.request()).status_code, 403)
        self.items.objects.filter.assert_not_called()

    def test_cross_account_rejected(self):
        self.payload["seller_account_id"] = "other-seller"
        self.assertEqual(octo_direct_order_preview(self.request()).status_code, 403)
        self.items.objects.filter.assert_not_called()

    def test_duplicate_rejected_before_order_query(self):
        self.payload["orders"].append(dict(self.payload["orders"][0]))
        self.assertEqual(octo_direct_order_preview(self.request()).status_code, 422)
        self.items.objects.filter.assert_not_called()
