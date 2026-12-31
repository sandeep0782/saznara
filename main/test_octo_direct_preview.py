from unittest import TestCase
from main.services.octo_direct_preview import (
    PreviewError, compare_preview, validate_preview
)


def item(order_id="test-1", quantity=1):
    return {"marketplace_order_item_id": order_id, "seller_sku": "SKU-1",
            "quantity": quantity, "size": "Free Size"}


def payload(orders=None, seller="test-seller"):
    return {"marketplace": "MEESHO", "seller_account_id": seller,
            "observed_tab": "Shipped", "orders": [item()] if orders is None else orders}


class DirectPreviewTests(TestCase):
    def test_valid(self):
        self.assertEqual(validate_preview(payload(), seller_account_id="test-seller"), [item()])

    def test_wrong_seller(self):
        with self.assertRaisesRegex(PreviewError, "seller_account_mismatch"):
            validate_preview(payload(seller="other"), seller_account_id="test-seller")

    def test_duplicate(self):
        with self.assertRaisesRegex(PreviewError, "duplicate_order_id"):
            validate_preview(payload([item(), item()]), seller_account_id="test-seller")

    def test_invalid_quantities(self):
        for quantity in (0, -1, True, 1.5, "1"):
            with self.subTest(quantity=quantity):
                with self.assertRaisesRegex(PreviewError, "invalid_quantity"):
                    validate_preview(payload([item(quantity=quantity)]), seller_account_id="test-seller")

    def test_empty_or_oversize(self):
        for rows in ([], [item(str(i)) for i in range(101)]):
            with self.assertRaisesRegex(PreviewError, "invalid_row_count"):
                validate_preview(payload(rows), seller_account_id="test-seller")

    def test_unknown_field(self):
        value = payload()
        value["orders"][0]["customer_phone"] = "test"
        with self.assertRaisesRegex(PreviewError, "invalid_row"):
            validate_preview(value, seller_account_id="test-seller")

    def test_wrong_tab(self):
        value = payload()
        value["observed_tab"] = "Pending"
        with self.assertRaisesRegex(PreviewError, "unsupported_observed_tab"):
            validate_preview(value, seller_account_id="test-seller")

    def test_compare_exact_missing_ambiguous_and_differences(self):
        orders = [item("same"), item("missing"), item("dup"), item("diff")]
        rows = [
            {**item("same"), "status": "shipped"},
            {**item("dup"), "status": "shipped"},
            {**item("dup"), "status": "shipped"},
            {**item("diff", 2), "seller_sku": "other", "size": "L", "status": "delivered"},
        ]
        result = compare_preview(orders, rows)
        self.assertEqual(result, {
            "records_received": 4, "matched": 2, "not_found": 1,
            "ambiguous": 1, "quantity_differences": 1, "sku_differences": 1,
            "size_differences": 1, "status_differences": 1,
            "all_fields_match": 1, "order_records_written": 0,
        })
