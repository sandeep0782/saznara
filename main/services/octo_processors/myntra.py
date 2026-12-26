"""
Myntra MDirect order report parser.

Original report values are preserved.
Quantity is provisionally assumed to be one per order line.
Return initiation does not confirm physical receipt.
"""

from datetime import datetime

from main.services.octo_processors.meesho import (
    OrderRowValidationError,
    parse_text,
    parse_price,
)

MARKETPLACE = "MYNTRA"
PROCESSOR_NAME = "myntra_orders"
PROCESSOR_VERSION = "1.0.0"
REPORT_TYPE = "orders"

REQUIRED_HEADERS = (
    "seller id",
    "warehouse id",
    "store order id",
    "order release id",
    "order line id",
    "seller order id",
    "order id fk",
    "created on",
    "style id",
    "seller sku code",
    "sku id",
    "myntra sku code",
    "size",
    "vendor article number",
    "brand",
    "style name",
    "article type",
    "order status",
    "packet id",
    "seller packet id",
    "courier code",
    "order tracking number",
    "seller warehouse id",
    "cancellation reason id fk",
    "cancellation reason",
    "packed on",
    "fmpu date",
    "inscanned on",
    "shipped on",
    "delivered on",
    "cancelled on",
    "rto creation date",
    "lost date",
    "return creation date",
    "final amount",
    "total mrp",
    "discount",
    "coupon discount",
    "shipping charge",
    "gift charge",
    "tax recovery",
    "city",
    "state",
    "zipcode",
    "gt charges",
    "seller price",
)

DATE_FIELDS = (
    "created on",
    "packed on",
    "fmpu date",
    "inscanned on",
    "shipped on",
    "delivered on",
    "cancelled on",
    "rto creation date",
    "lost date",
    "return creation date",
)


def normalize_header(value):
    return str(value or "").strip().lstrip(
        "\ufeff"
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
            "Unsupported Myntra order report."
        )

    normalized = [
        normalize_header(value)
        for value in header
    ]

    return {
        name: normalized.index(name)
        for name in REQUIRED_HEADERS
    }


def parse_datetime(value, field, required=False):

    if isinstance(value, dict):
        value = value.get("value")

    text = str(value or "").strip()

    if not text:
        if required:
            raise OrderRowValidationError(
                f"{field} is required."
            )
        return None

    for date_format in (
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
    ):
        try:
            return datetime.strptime(
                text, date_format
            )
        except ValueError:
            continue

    raise OrderRowValidationError(
        f"Invalid {field}: {value!r}"
    )


def normalize_status(values, dates):

    code = str(
        values.get("order status") or ""
    ).strip().upper()

    if dates["lost date"]:
        return "lost"

    if dates["rto creation date"]:
        return "rto_initiated"

    if dates["return creation date"]:
        if dates["delivered on"]:
            return "customer_return"
        return "unknown"

    if code == "RTO":
        return "rto_initiated"

    if dates["cancelled on"]:
        return "cancelled"

    if dates["delivered on"]:
        return "delivered"

    if dates["shipped on"]:
        return "shipped"

    if code == "WP":
        return "created"

    return "unknown"


def parse_order_row(row_data, column_mapping):

    if not isinstance(row_data, (list, tuple)):
        raise OrderRowValidationError(
            "Invalid report row."
        )

    if not column_mapping:
        raise OrderRowValidationError(
            "Column mapping is missing."
        )

    if len(row_data) <= max(column_mapping.values()):
        raise OrderRowValidationError(
            "Report row has missing columns."
        )

    values = {
        name: row_data[index]
        for name, index in column_mapping.items()
    }

    dates = {
        field: parse_datetime(
            values[field],
            field,
            required=(field == "created on"),
        )
        for field in DATE_FIELDS
    }

    order_id = parse_text(
        values["store order id"],
        "Store Order ID",
        200,
        required=True,
    )

    item_id = parse_text(
        values["order line id"],
        "Order Line ID",
        200,
        required=True,
    )

    seller_id = parse_text(
        values["seller id"],
        "Seller ID",
        150,
        required=True,
    )

    raw_status = parse_text(
        values["order status"],
        "Order Status",
        300,
        required=True,
    )

    final_amount = parse_price(
        values["final amount"],
        "Final Amount",
    )

    total_mrp = parse_price(
        values["total mrp"],
        "Total MRP",
    )

    seller_price = parse_price(
        values["seller price"],
        "Seller Price",
    )

    return {
        "marketplace_order_id": order_id,
        "marketplace_order_item_id": item_id,

        "marketplace_seller_id": seller_id,

        "order_release_id": parse_text(
            values["order release id"],
            "Order Release ID",
            200,
            required=True,
        ),

        "order_date": dates["created on"].date(),

        "order_created_at_raw": str(
            values["created on"]
        ),

        "credit_reason": raw_status,
        "status": normalize_status(values, dates),

        "order_source": "MYNTRA",

        "customer_state": parse_text(
            values["state"], "State", 100
        ),

        "packet_id": parse_text(
            values["packet id"], "Packet ID", 200
        ),

        "marketplace_catalog_id": parse_text(
            values["style id"], "Style ID", 200
        ),

        "seller_sku": parse_text(
            values["seller sku code"],
            "Seller SKU Code",
            200,
        ),

        "product_name": parse_text(
            values["style name"], "Style Name", 300
        ),

        "size": parse_text(
            values["size"], "Size", 100
        ),

        "quantity": 1,
        "quantity_basis": "assumed_one_per_line",

        "supplier_listed_price": None,
        "supplier_discounted_price": None,

        "reported_mrp": total_mrp,
        "reported_final_amount": final_amount,
        "reported_seller_price": seller_price,

        "reported_price_basis": "unknown",
        "currency": "INR",

        "unit_selling_price": None,
        "unit_purchase_cost": None,
        "tax_amount": None,
        "discount_amount": None,

        "return_initiated": bool(
            dates["return creation date"]
        ),

        "rto_initiated": bool(
            dates["rto creation date"]
            or raw_status.upper() == "RTO"
        ),

        "delivery_reported": bool(
            dates["delivered on"]
        ),

        "lifecycle_dates": {
            key: value.isoformat()
            if value else None
            for key, value in dates.items()
        },

        "original_fields": dict(values),
    }
