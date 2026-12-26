
"""Flipkart Orders Report processor."""

from datetime import datetime
from decimal import Decimal, InvalidOperation
import re

from main.services.octo_processors.meesho import (
    OrderRowValidationError,
)

MARKETPLACE = "FLIPKART"
PROCESSOR_NAME = "flipkart_orders"
PROCESSOR_VERSION = "1.1.0"
REPORT_TYPE = "orders"

REQUIRED_HEADERS = tuple("""
order_item_id
order_id
fulfilment_source
fulfilment_type
order_date
order_approval_date
order_item_status
sku
fsn
product_title
quantity
serial_no_imei
delivery_logistics_partner
pickup_logistics_partner
delivery_tracking_id
forward_logistics_form
forward_logistics_form_no
order_cancellation_date
cancellation_reason
cancellation_sub_reason
order_return_approval_date
return_id
return_reason
return_sub_reason
procurement_dispatch_sla
dispatch_after_date
dispatch_by_date
order_ready_for_dispatch_on_date
dispatched_date
dispatch_sla_breached
seller_pickup_reattempts
delivery_sla
deliver_by_date
order_delivery_date
delivery_sla_breached
order_service_completion_date
service_by_date
service_completion_sla
service_sla_breached
""".split())

DATE_FIELDS = (
    "order_date",
    "order_approval_date",
    "order_cancellation_date",
    "order_return_approval_date",
    "dispatch_after_date",
    "dispatch_by_date",
    "order_ready_for_dispatch_on_date",
    "dispatched_date",
    "deliver_by_date",
    "order_delivery_date",
    "order_service_completion_date",
    "service_by_date",
)

STATUS_MAP = {
    "created": "created",
    "order placed": "created",
    "on hold": "created",
    "approved": "confirmed",
    "confirmed": "confirmed",
    "ready to dispatch": "ready_to_ship",
    "ready for dispatch": "ready_to_ship",
    "ready to ship": "ready_to_ship",
    "shipped": "shipped",
    "dispatched": "shipped",
    "delivered": "delivered",
    "cancelled": "cancelled",
    "canceled": "cancelled",
    "rto": "rto_initiated",
    "rto initiated": "rto_initiated",
    "return to origin": "rto_initiated",
    "rto complete": "rto_complete",
    "rto completed": "rto_complete",
    "rto locked": "rto_locked",
    "rto ofd": "rto_ofd",
    "rto delivery failed": "rto_delivery_failed",
    "customer return": "customer_return",
    "lost": "lost",
}


def unwrap(value):

    if isinstance(value, dict):
        return value.get("value")

    return value


def normalize_header(value):

    return str(
        unwrap(value) or ""
    ).strip().lstrip("\ufeff").strip().lower()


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
            "Unsupported Flipkart order report."
        )

    normalized = [
        normalize_header(value)
        for value in header
    ]

    return {
        name: normalized.index(name)
        for name in REQUIRED_HEADERS
    }


def text_value(value, field, limit, required=False):

    value = unwrap(value)

    result = (
        "" if value is None
        else str(value).strip()
    )

    if required and not result:

        raise OrderRowValidationError(
            f"{field} is required."
        )

    if len(result) > limit:

        raise OrderRowValidationError(
            f"{field} exceeds maximum length."
        )

    return result


def identifier(value, field, required=False):

    value = unwrap(value)

    if isinstance(value, bool):

        raise OrderRowValidationError(
            f"Invalid {field}."
        )

    if isinstance(value, (int, float, Decimal)):

        try:

            number = Decimal(str(value))

            if (
                not number.is_finite()
                or number != number.to_integral_value()
                or number < 0
                or number >= Decimal("1000000000000000")
            ):
                raise ValueError

            value = str(int(number))

        except (InvalidOperation, ValueError):

            raise OrderRowValidationError(
                f"{field} may have lost Excel precision."
            )

    result = text_value(
        value, field, 200, required
    )

    if re.fullmatch(
        r"[+-]?\d+(?:\.\d+)?[eE][+-]?\d+",
        result,
    ):

        raise OrderRowValidationError(
            f"{field} uses scientific notation."
        )

    return result


def parse_quantity(value):

    value = unwrap(value)

    try:

        number = Decimal(str(value).strip())

        if (
            not number.is_finite()
            or number != number.to_integral_value()
            or number <= 0
            or number > 2147483647
        ):
            raise ValueError

        return int(number)

    except (InvalidOperation, ValueError):

        raise OrderRowValidationError(
            f"Invalid quantity: {value!r}"
        )


def parse_datetime(value, field, required=False):

    value = unwrap(value)

    if value is None or str(value).strip() in ("", "-"):

        if required:

            raise OrderRowValidationError(
                f"{field} is required."
            )

        return None

    if isinstance(value, datetime):
        return value

    value = str(value).strip()

    try:
        return datetime.fromisoformat(value)
    except ValueError:
        pass

    for date_format in (
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%d/%m/%Y %H:%M:%S",
        "%d-%m-%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%d-%m-%Y %H:%M",
    ):

        try:
            return datetime.strptime(value, date_format)
        except ValueError:
            continue

    raise OrderRowValidationError(
        f"Invalid {field}: {value!r}"
    )


def normalize_status(raw_status, values, dates):

    code = " ".join(
        re.sub(r"[_-]+", " ", raw_status.lower()).split()
    )

    status = STATUS_MAP.get(code, "unknown")

    if code in {"returned", "return requested"}:

        delivered = dates["order_delivery_date"]
        dispatched = dates["dispatched_date"]
        approval = dates["order_return_approval_date"]

        if delivered and (
            not approval
            or approval.date() >= delivered.date()
        ):

            return "customer_return"

        if dispatched and not delivered:

            if code == "return requested":

                return "rto_initiated"

            if approval and identifier(
                values["return_id"],
                "Return ID",
            ):

                return "rto_complete"

        return "unknown"

    if status.startswith("rto_"):
        return status

    if status in {"customer_return", "lost"}:
        return status

    return_id = identifier(
        values["return_id"],
        "Return ID",
    )

    approval = dates["order_return_approval_date"]
    delivered = dates["order_delivery_date"]

    if return_id or approval:

        if (
            return_id
            and approval
            and delivered
            and approval.date() >= delivered.date()
            and status != "cancelled"
        ):

            return "customer_return"

        return "unknown"

    return status


def clean_export_text(value):

    value = unwrap(value)

    if isinstance(value, str):

        value = value.strip()

        quote = '"' * 3

        if (
            value.startswith(quote)
            and value.endswith(quote)
            and len(value) >= 6
        ):

            value = value[3:-3].strip()

    return value


def clean_seller_sku(value):

    value = clean_export_text(value)

    if isinstance(value, str):

        if value.upper().startswith("SKU:"):
            value = value[4:].strip()

    return identifier(value, "SKU")


def parse_order_row(row_data, column_mapping):

    if not isinstance(row_data, (list, tuple)):

        raise OrderRowValidationError("Invalid report row.")

    if not column_mapping:

        raise OrderRowValidationError("Missing column mapping.")

    if len(row_data) <= max(column_mapping.values()):

        raise OrderRowValidationError("Missing report columns.")

    values = {
        name: row_data[index]
        for name, index in column_mapping.items()
    }

    dates = {
        field: parse_datetime(
            values[field],
            field,
            required=(field == "order_date"),
        )
        for field in DATE_FIELDS
    }

    raw_status = text_value(
        values["order_item_status"],
        "Order Status",
        300,
        True,
    )

    status = normalize_status(raw_status, values, dates)

    return {
        "marketplace_order_id": identifier(
            values["order_id"], "Order ID", True
        ),
        "marketplace_order_item_id": identifier(
            values["order_item_id"], "Order Item ID", True
        ),

        "order_release_id": "",
        "order_date": dates["order_date"].date(),

        "credit_reason": raw_status,
        "status": status,

        "order_source": "FLIPKART",
        "customer_state": "",
        "packet_id": "",

        "marketplace_catalog_id": identifier(
            values["fsn"], "FSN"
        ),
        "seller_sku": clean_seller_sku(
            values["sku"]
        ),
        "product_name": text_value(
            clean_export_text(values["product_title"]),
            "Product Title",
            300
        ),
        "size": "",

        "quantity": parse_quantity(values["quantity"]),
        "quantity_basis": "reported",

        "supplier_listed_price": None,
        "supplier_discounted_price": None,
        "reported_mrp": None,
        "reported_final_amount": None,
        "reported_seller_price": None,

        "reported_price_basis": "unknown",
        "currency": "INR",

        "unit_selling_price": None,
        "unit_purchase_cost": None,
        "tax_amount": None,
        "discount_amount": None,

        "forward_tracking_id": identifier(
            values["delivery_tracking_id"],
            "Delivery Tracking ID",
        ),

        "marketplace_return_id": identifier(
            values["return_id"],
            "Return ID",
        ),

        "return_reason": text_value(
            values["return_reason"],
            "Return Reason",
            2000,
        ),

        "cancellation_reason": text_value(
            values["cancellation_reason"],
            "Cancellation Reason",
            2000,
        ),

        "delivery_reported": bool(
            dates["order_delivery_date"]
        ),

        "return_initiated": bool(
            dates["order_return_approval_date"]
            or unwrap(values["return_id"])
            or status == "customer_return"
            or status.startswith("rto_")
        ),

        "rto_initiated": status.startswith("rto_"),

        "return_classification_basis": (
            "reported_delivery_and_dispatch_evidence"
            if raw_status.upper() in {
                "RETURNED",
                "RETURN_REQUESTED",
            }
            and status != "unknown"
            else ""
        ),

        "lifecycle_dates": {
            key: value.isoformat() if value else None
            for key, value in dates.items()
        },

        "original_fields": dict(values),
    }
