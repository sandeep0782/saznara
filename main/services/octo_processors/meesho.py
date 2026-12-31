"""
Meesho marketplace report configuration.

Original report values must remain unchanged.
Marketplace-reported statuses do not confirm physical
return receipts or bank payment receipts.
"""

MARKETPLACE = "MEESHO"

PROCESSOR_NAME = "meesho_orders"
PROCESSOR_VERSION = "1.1.0"

REPORT_TYPE = "orders"

FIELD_MAPPING = {
    "Reason for Credit Entry": "credit_reason",
    "Sub Order No": "marketplace_order_id",
    "Catalog ID": "marketplace_catalog_id",
    "Order Date": "order_date",
    "Order source": "order_source",
    "Customer State": "customer_state",
    "Product Name": "product_name",
    "SKU": "seller_sku",
    "Size": "size",
    "Quantity": "quantity",
    "Supplier Listed Price (Incl. GST + Commission)":
        "supplier_listed_price",
    "Supplier Discounted Price (Incl GST and Commision)":
        "supplier_discounted_price",
    "Packet Id": "packet_id",
}

REQUIRED_HEADERS = tuple(FIELD_MAPPING.keys())

REQUIRED_VALUES = (
    "marketplace_order_id",
    "order_date",
    "quantity",
)

STATUS_MAPPING = {
    "DELIVERED": "delivered",
    "CANCELLED": "cancelled",
    "RTO_INITIATED": "rto_initiated",
    "RTO_COMPLETE": "rto_complete",
    "RTO_LOCKED": "rto_locked",
    "SHIPPED": "shipped",
    "RTO_OFD": "rto_ofd",
    "RTO_DELIVERY_FAILED": "rto_delivery_failed",
    "READY_TO_SHIP": "ready_to_ship",
    "LOST": "lost",
}

ORDER_DATE_FORMATS = (
    "%Y-%m-%d",
)

DEFAULT_CURRENCY = "INR"

DEFAULT_PRICE_BASIS = "unknown"


def normalize_header(value):
    if value is None:
        return ""

    return str(value).strip().lstrip("\ufeff").strip()


def recognize_order_report(header):
    """
    Recognize the supported Meesho order report structure.

    Column order may differ.
    Required columns must exist exactly once.
    Additional columns are permitted.
    """

    normalized = [
        normalize_header(value)
        for value in header
    ]

    return all(
        normalized.count(name) == 1
        for name in REQUIRED_HEADERS
    )


def get_column_mapping(header):
    """
    Return OCTO field names and their source column positions.
    """

    if not recognize_order_report(header):
        raise ValueError(
            "Unsupported Meesho order report structure."
        )

    normalized = [
        normalize_header(value)
        for value in header
    ]

    return {
        target: normalized.index(original)
        for original, target in FIELD_MAPPING.items()
    }


def normalize_status(value):
    """
    Preserve the original value separately.

    Unrecognized statuses remain unknown.
    """

    if value is None:
        return "unknown"

    return STATUS_MAPPING.get(
        str(value).strip().upper(),
        "unknown",
    )



from datetime import datetime
from decimal import Decimal, InvalidOperation


class OrderRowValidationError(ValueError):
    pass


def parse_text(value, field, max_length, required=False):

    result = "" if value is None else str(value).strip()

    if required and not result:
        raise OrderRowValidationError(
            f"{field} is required."
        )

    if len(result) > max_length:
        raise OrderRowValidationError(
            f"{field} exceeds {max_length} characters."
        )

    return result


def parse_quantity(value):

    try:
        quantity = Decimal(str(value).strip())

        if (
            not quantity.is_finite()
            or quantity <= 0
            or quantity != quantity.to_integral_value()
            or quantity > 2147483647
        ):
            raise ValueError

        return int(quantity)

    except (InvalidOperation, ValueError, TypeError):
        raise OrderRowValidationError(
            f"Invalid quantity: {value!r}"
        )


def parse_price(value, field):

    if value is None or str(value).strip() == "":
        return None

    try:
        amount = Decimal(str(value).strip())

        if not amount.is_finite() or amount < 0:
            raise ValueError

        if amount >= Decimal("1000000000000"):
            raise ValueError

        rounded = amount.quantize(Decimal("0.01"))

        if rounded != amount:
            raise ValueError

        return rounded

    except (InvalidOperation, ValueError, TypeError):
        raise OrderRowValidationError(
            f"Invalid {field}: {value!r}"
        )


def parse_order_date(value):

    if isinstance(value, dict):
        if value.get("type") in ("date", "datetime"):
            value = value.get("value")

    text = "" if value is None else str(value).strip()

    for date_format in ORDER_DATE_FORMATS:
        try:
            return datetime.strptime(
                text, date_format
            ).date()
        except ValueError:
            continue

    raise OrderRowValidationError(
        f"Invalid order date: {value!r}"
    )


def parse_order_row(row_data, column_mapping):

    if not isinstance(row_data, (list, tuple)):
        raise OrderRowValidationError(
            "Report row must contain a list of cells."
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
        field: row_data[index]
        for field, index in column_mapping.items()
    }

    order_id = parse_text(
        values["marketplace_order_id"],
        "Sub Order No",
        200,
        required=True,
    )

    credit_reason = parse_text(
        values["credit_reason"],
        "Reason for Credit Entry",
        300,
    )

    return {
        "marketplace_order_id": order_id,

        "marketplace_order_item_id": order_id,

        "order_date": parse_order_date(
            values["order_date"]
        ),

        "credit_reason": credit_reason,

        "status": normalize_status(
            credit_reason
        ),

        "order_source": parse_text(
            values["order_source"],
            "Order source",
            100,
        ),

        "customer_state": parse_text(
            values["customer_state"],
            "Customer State",
            100,
        ),

        "packet_id": parse_text(
            values["packet_id"],
            "Packet Id",
            200,
        ),

        "marketplace_catalog_id": parse_text(
            values["marketplace_catalog_id"],
            "Catalog ID",
            200,
        ),

        "seller_sku": parse_text(
            values["seller_sku"],
            "SKU",
            200,
        ),

        "product_name": parse_text(
            values["product_name"],
            "Product Name",
            300,
        ),

        "size": parse_text(
            values["size"],
            "Size",
            100,
        ),

        "quantity": parse_quantity(
            values["quantity"]
        ),

        "supplier_listed_price": parse_price(
            values["supplier_listed_price"],
            "Supplier Listed Price",
        ),

        "supplier_discounted_price": parse_price(
            values["supplier_discounted_price"],
            "Supplier Discounted Price",
        ),

        "reported_price_basis": DEFAULT_PRICE_BASIS,

        "currency": DEFAULT_CURRENCY,

        "unit_selling_price": None,

        "unit_purchase_cost": None,

        "tax_amount": None,

        "discount_amount": None,
    }
