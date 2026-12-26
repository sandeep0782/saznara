
"""Nykaa marketplace order report processor."""

from datetime import datetime
from decimal import Decimal, InvalidOperation
from main.services.octo_processors.meesho import (
    OrderRowValidationError,
)

MARKETPLACE = "NYKAA"
PROCESSOR_NAME = "nykaa_orders"
PROCESSOR_VERSION = "1.0.0"
REPORT_TYPE = "orders"

REQUIRED_HEADERS = tuple("""
MagentoOrderNo|orderno|SKUCode|SKUName|EXTLINENO|Status|OrderQty|ShippedQty|Mrp|UnitPrice|DiscountAmount|LineItemTotal|ShippingCharge|SellerId|VendorName|Category|Mode|OrderDate|ShippedDate|DeliveredDate|AWBNo|TransName|Invoicedate|ReasonForCancellation|Brand|CancelRemark|CommentHistory|Return Code|Return Type|Return Status|Return Create Reason|OrderSource|upddate|Is Replacement|Original OrderNo|city|State|Pincode|Country|Currency|HSNCode|CancelledDate|SellingPrice|InvoiceNo|VendorType|Discount code|Order Tag|OnHold|TaxPercent|CGSTTaxPercent|SGSTTaxPercent|IGSTTaxPercent|TaxAmount|CGSTAmount|SGSTAmount|IGSTAmount|Unhold Date|LocationType|Weight|ShipByDate|Tagloop BarCode|OMS Partner
""".strip().lower().split("|"))


def normalize_header(value):
    return str(value or "").strip().lstrip(
        chr(0xfeff)
    ).strip().lower()


def recognize_order_report(header):
    normalized = [
        normalize_header(x) for x in header
    ]
    return all(
        normalized.count(k) == 1
        for k in REQUIRED_HEADERS
    )


def get_column_mapping(header):

    if not recognize_order_report(header):
        raise OrderRowValidationError(
            "Unsupported Nykaa order report."
        )

    h = [normalize_header(x) for x in header]

    return {
        k: h.index(k)
        for k in REQUIRED_HEADERS
    }


def normalize_status(values):

    status = str(
        values.get("status") or ""
    ).strip().lower()

    ret_type = str(
        values.get("return type") or ""
    ).strip().lower()

    ret_status = str(
        values.get("return status") or ""
    ).strip().lower()

    if status == "rto delivered":
        return "rto_complete"

    if ret_type == "rto":

        if ret_status == "reverse pickup delivered":
            return "rto_complete"

        if (
            ret_status in {
                "confirmed",
                "reverse pickup done",
            }
            or status == "rto"
        ):
            return "rto_initiated"

        return "unknown"

    if ret_type == "raise return":

        if (
            status == "returned"
            or ret_status in {
                "confirmed",
                "reverse pickup done",
                "reverse pickup delivered",
            }
        ):
            return "customer_return"

        return "unknown"

    if ret_type:
        return "unknown"

    return {
        "delivered": "delivered",
        "shipped": "shipped",
        "cancelled": "cancelled",
        "canceled": "cancelled",
        "rto": "rto_initiated",
    }.get(status, "unknown")


def parse_order_row(row_data, column_mapping):

    if (
        not column_mapping
        or len(row_data) <= max(column_mapping.values())
    ):
        raise OrderRowValidationError(
            "Incomplete Nykaa row."
        )

    v = {
        k: row_data[i]
        for k, i in column_mapping.items()
    }

    def cell(k):

        x = v.get(k)

        return (
            x.get("value")
            if isinstance(x, dict)
            else x
        )

    def txt(k, limit=200, required=False):

        x = cell(k)

        s = "" if x is None else str(x).strip()

        if len(s) > limit or (required and not s):
            raise OrderRowValidationError(
                f"Invalid {k}."
            )

        return s

    def ident(k, limit=200):

        if not isinstance(cell(k), str):
            raise OrderRowValidationError(
                f"{k} must be text to preserve identifiers."
            )

        return txt(k, limit, True)

    def number(k, required=False):

        x = cell(k)

        if x is None or str(x).strip() == "":

            if required:
                raise OrderRowValidationError(
                    f"Missing {k}."
                )

            return None

        try:
            n = Decimal(str(x).strip())

        except (InvalidOperation, ValueError):
            raise OrderRowValidationError(
                f"Invalid {k}."
            )

        if not n.is_finite():
            raise OrderRowValidationError(
                f"Invalid {k}."
            )

        return n

    def quantity(k, required=False):

        n = number(k, required)

        if n is None:
            return None

        if (
            n < 0
            or n != n.to_integral_value()
            or n > 2147483647
        ):
            raise OrderRowValidationError(
                f"Invalid {k}."
            )

        return int(n)

    dates = {}

    for k in (
        "orderdate",
        "shippeddate",
        "delivereddate",
        "invoicedate",
        "cancelleddate",
        "upddate",
        "shipbydate",
        "unhold date",
    ):

        s = txt(k)

        try:

            dates[k] = (
                datetime.fromisoformat(s).isoformat()
                if s else None
            )

        except ValueError:
            raise OrderRowValidationError(
                f"Invalid {k}."
            )

    if not dates["orderdate"]:
        raise OrderRowValidationError(
            "Missing OrderDate."
        )

    currency = txt("currency").upper()

    if currency in {"INDIAN RUPEE", "INR"}:
        currency = "INR"

    else:
        raise OrderRowValidationError(
            "Unsupported Nykaa currency."
        )

    status = normalize_status(v)
    sku = ident("skucode")

    return {

        "marketplace_order_id":
            ident("magentoorderno"),

        "marketplace_order_item_id":
            ident("extlineno"),

        "marketplace_seller_id":
            ident("sellerid", 150),

        "order_release_id": "",

        "order_date":
            datetime.fromisoformat(
                dates["orderdate"]
            ).date(),

        "order_created_at_raw": txt("orderdate"),

        "credit_reason": txt("status", 300, True),

        "status": status,

        "order_source": "NYKAA",

        "customer_state": txt("state", 100),

        "packet_id": "",

        "marketplace_catalog_id": sku,

        "seller_sku": sku,

        "product_name": txt("skuname", 300),

        "size": "",

        "quantity": quantity("orderqty", True),

        "quantity_basis": "reported",

        "reported_shipped_quantity":
            quantity("shippedqty"),

        "supplier_listed_price": None,

        "supplier_discounted_price": None,

        "reported_mrp": number("mrp"),

        "reported_final_amount":
            number("lineitemtotal"),

        "reported_seller_price": None,

        "reported_unit_price":
            number("unitprice"),

        "reported_selling_price":
            number("sellingprice"),

        "reported_shipping_charge":
            number("shippingcharge"),

        "reported_discount_amount":
            number("discountamount"),

        "reported_tax_amount":
            number("taxamount"),

        "reported_price_basis": "unknown",

        "currency": currency,

        "unit_selling_price": None,

        "unit_purchase_cost": None,

        "tax_amount": None,

        "discount_amount": None,

        "return_initiated":
            status == "customer_return",

        "rto_initiated":
            status in {
                "rto_initiated",
                "rto_complete",
            },

        "delivery_reported":
            bool(dates["delivereddate"]),

        "lifecycle_dates": dates,

        "original_fields": v,
    }
