"""Amazon India All Orders report processor."""

import re
from decimal import Decimal
from datetime import datetime
from zoneinfo import ZoneInfo

from main.services.octo_processors.meesho import (
    OrderRowValidationError,
)

MARKETPLACE = "AMAZON"
PROCESSOR_NAME = "amazon_orders"
PROCESSOR_VERSION = "1.0.0"
REPORT_TYPE = "orders"

REQUIRED_HEADERS = (
    "amazon-order-id", "merchant-order-id", "purchase-date",
    "last-updated-date", "order-status", "fulfillment-channel",
    "sales-channel", "order-channel", "url", "ship-service-level",
    "product-name", "sku", "asin", "item-status", "quantity",
    "currency", "item-price", "item-tax", "shipping-price",
    "shipping-tax", "gift-wrap-price", "gift-wrap-tax",
    "item-promotion-discount", "ship-promotion-discount",
    "ship-city", "ship-state", "ship-postal-code", "ship-country",
    "promotion-ids", "is-business-order", "purchase-order-number",
    "price-designation", "fulfilled-by", "is-iba", "order-item-id",
)

MONEY_FIELDS = (
    "item-price", "item-tax", "shipping-price", "shipping-tax",
    "gift-wrap-price", "gift-wrap-tax",
    "item-promotion-discount", "ship-promotion-discount",
)

STATUS_MAP = {
    "pending": "created",
    "pending availability": "created",
    "unshipped": "confirmed",
    "shipped": "shipped",
    "shipped - picked up": "shipped",
    "shipped - out for delivery": "shipped",
    "shipped - delivered to buyer": "delivered",
    "shipped - returning to seller": "rto_initiated",
    "shipped - returned to seller": "rto_complete",
    "cancelled": "cancelled",
    "canceled": "cancelled",
}


def normalize_header(value):

    return str(value or "").strip().lstrip(
        chr(0xfeff)
    ).strip().lower()


def recognize_order_report(header):

    normalized = [
        normalize_header(value)
        for value in header
    ]

    return all(
        normalized.count(name) == 1
        for name in REQUIRED_HEADERS
    )


def get_column_mapping(header):

    if not recognize_order_report(header):

        raise OrderRowValidationError(
            "Unsupported Amazon order report."
        )

    normalized = [
        normalize_header(value)
        for value in header
    ]

    return {
        name: normalized.index(name)
        for name in REQUIRED_HEADERS
    }


def text_value(value, field, limit=None, required=False):

    if isinstance(value, dict):
        raise OrderRowValidationError(f"Invalid {field}.")

    text = "" if value is None else str(value).strip()

    if (
        (required and not text)
        or (limit and len(text) > limit)
    ):
        raise OrderRowValidationError(f"Invalid {field}.")

    return text


def identifier(value, field, pattern):

    if (
        not isinstance(value, str)
        or not re.fullmatch(pattern, value.strip())
    ):

        raise OrderRowValidationError(
            f"Invalid {field}; preserve IDs as text."
        )

    return value.strip()


def parse_timestamp(value, field, required=False):

    text = text_value(value, field, required=required)

    if not text:
        return None

    try:

        result = datetime.fromisoformat(
            text.replace("Z", "+00:00")
        )

        if result.utcoffset() is None:
            raise ValueError("Timezone missing")

        return result

    except ValueError:

        raise OrderRowValidationError(
            f"Invalid {field} timestamp."
        )


def parse_money(value, field):

    text = text_value(value, field)

    if not text:
        return None

    if not re.fullmatch(
        r"-?[0-9]+(?:[.][0-9]{1,2})?",
        text,
    ):

        raise OrderRowValidationError(
            f"Invalid {field}."
        )

    amount = Decimal(text)

    if abs(amount) > Decimal("999999999999.99"):

        raise OrderRowValidationError(
            f"{field} exceeds limit."
        )

    return amount


def normalize_status(order_status, item_status):

    item = item_status.casefold()

    if item in {"cancelled", "canceled"}:
        return "cancelled"

    status = STATUS_MAP.get(
        order_status.casefold(), "unknown"
    )

    if item == "unshipped" and status in {
        "shipped", "delivered",
        "rto_initiated", "rto_complete",
    }:

        return "unknown"

    return status


def parse_quantity(value, status):

    text = text_value(
        value, "Quantity", required=True
    )

    if not re.fullmatch(r"[0-9]{1,10}", text):

        raise OrderRowValidationError(
            "Invalid Amazon quantity."
        )

    quantity = int(text)

    if (
        quantity > 2147483647
        or (quantity == 0 and status != "cancelled")
    ):

        raise OrderRowValidationError(
            "Invalid quantity for Amazon status."
        )

    return quantity


def parse_order_row(row_data, column_mapping):

    if (
        not isinstance(row_data, (list, tuple))
        or not column_mapping
        or len(row_data) <= max(column_mapping.values())
    ):

        raise OrderRowValidationError(
            "Amazon report row has missing columns."
        )

    values = {
        key: row_data[index]
        for key, index in column_mapping.items()
    }

    order_id = identifier(
        values["amazon-order-id"],
        "Order ID",
        r"[0-9]{3}-[0-9]{7}-[0-9]{7}",
    )

    item_id = identifier(
        values["order-item-id"],
        "Order Item ID",
        r"[0-9]{1,200}",
    )

    purchase = parse_timestamp(
        values["purchase-date"],
        "Purchase Date",
        True,
    )

    updated = parse_timestamp(
        values["last-updated-date"],
        "Last Updated Date",
    )

    raw_status = text_value(
        values["order-status"],
        "Order Status", 300, True,
    )

    raw_item_status = text_value(
        values["item-status"],
        "Item Status", 100,
    )

    status = normalize_status(
        raw_status, raw_item_status
    )

    quantity = parse_quantity(
        values["quantity"], status
    )

    amounts = {
        field: parse_money(values[field], field)
        for field in MONEY_FIELDS
    }

    currency = text_value(
        values["currency"], "Currency", 3
    )

    currency_basis = "reported"

    if not currency:

        if (
            status == "cancelled"
            and values["sales-channel"] == "Amazon.in"
            and all(
                value is None
                for value in amounts.values()
            )
        ):

            currency = "INR"
            currency_basis = "inferred_from_indian_sales_channel"

        else:

            raise OrderRowValidationError(
                "Missing Amazon currency."
            )

    if not re.fullmatch(r"[A-Z]{3}", currency):

        raise OrderRowValidationError(
            "Invalid Amazon currency."
        )

    return {
        "marketplace_order_id": order_id,
        "marketplace_order_item_id": item_id,
        "marketplace_seller_id": "",
        "order_release_id": "",

        "order_date": purchase.astimezone(
            ZoneInfo("Asia/Kolkata")
        ).date(),

        "order_created_at_raw": purchase.isoformat(),
        "credit_reason": raw_status,
        "reported_item_status": raw_item_status,
        "status": status,
        "order_source": "AMAZON",

        "customer_state": text_value(
            values["ship-state"], "State", 100
        ),

        "packet_id": "",

        "marketplace_catalog_id": text_value(
            values["asin"], "ASIN", 200
        ),

        "seller_sku": text_value(
            values["sku"], "Seller SKU", 200, True
        ),

        "product_name": text_value(
            values["product-name"], "Product Name", 300
        ),

        "size": "",
        "quantity": quantity,
        "quantity_basis": "reported",

        "supplier_listed_price": None,
        "supplier_discounted_price": None,
        "reported_mrp": None,
        "reported_final_amount": None,
        "reported_seller_price": None,
        "reported_price_basis": "unknown",

        **{
            "reported_" + field.replace("-", "_"): value
            for field, value in amounts.items()
        },

        "currency": currency,
        "currency_basis": currency_basis,

        "unit_selling_price": None,
        "unit_purchase_cost": None,
        "tax_amount": None,
        "discount_amount": None,

        "return_initiated": False,

        "rto_initiated": status in {
            "rto_initiated", "rto_complete"
        },

        "delivery_reported": status == "delivered",

        "return_classification_basis": (
            "amazon_order_status"
            if status.startswith("rto_")
            else None
        ),

        "lifecycle_dates": {
            "purchase-date": purchase.isoformat(),
            "last-updated-date":
                updated.isoformat() if updated else None,
        },

        "original_fields": dict(values),
    }
