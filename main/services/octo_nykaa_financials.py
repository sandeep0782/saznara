"""Nykaa reported financial values."""

from decimal import Decimal, InvalidOperation

AMOUNT_FIELDS = (
    "mrp",
    "unit_price",
    "selling_price",
    "final_amount",
    "shipping_charge",
    "discount_amount",
    "tax_amount",
)

LABELS = {
    "mrp": "Reported MRP",
    "unit_price": "Unit Price",
    "selling_price": "Selling Price",
    "final_amount": "Final Amount",
    "shipping_charge": "Shipping Charge",
    "discount_amount": "Discount",
    "tax_amount": "Reported Tax",
}


def extract_nykaa_amounts(raw_data):
    raw_data = raw_data if isinstance(raw_data, dict) else {}
    result = {}

    for field in AMOUNT_FIELDS:
        value = raw_data.get("reported_" + field)

        if value is None or value == "":
            result[field] = None
            continue

        try:
            amount = Decimal(str(value))
            result[field] = amount if amount.is_finite() else None
        except (InvalidOperation, ValueError):
            result[field] = None

    return result


def summarize_nykaa_rows(rows):
    groups = {}

    for currency, status, amounts in rows:
        currency = currency or "Unknown"

        if currency not in groups:
            groups[currency] = {
                "currency": currency,
                "items": 0,
                "priced_items": 0,
                "missing_final_amount": 0,
                **dict.fromkeys(AMOUNT_FIELDS),
                "delivered_final_amount": None,
                "customer_return_final_amount": None,
                "rto_final_amount": None,
                "cancelled_final_amount": None,
            }

        group = groups[currency]
        group["items"] += 1

        for field in AMOUNT_FIELDS:
            amount = amounts.get(field)

            if amount is not None:
                group[field] = (
                    (group[field] or Decimal("0")) + amount
                )

        final = amounts.get("final_amount")

        if final is None:
            group["missing_final_amount"] += 1
            continue

        group["priced_items"] += 1

        key = {
            "delivered": "delivered_final_amount",
            "customer_return": "customer_return_final_amount",
            "cancelled": "cancelled_final_amount",
        }.get(status)

        if status.startswith("rto_"):
            key = "rto_final_amount"

        if key:
            group[key] = (
                (group[key] or Decimal("0")) + final
            )

    for group in groups.values():
        group["metrics"] = [
            (LABELS[field], group[field])
            for field in AMOUNT_FIELDS
        ]

        group["metrics"].extend([
            ("Delivered Value", group["delivered_final_amount"]),
            ("Customer Return Value", group["customer_return_final_amount"]),
            ("RTO Value", group["rto_final_amount"]),
            ("Cancelled Value", group["cancelled_final_amount"]),
        ])

    return {
        "items": sum(g["items"] for g in groups.values()),
        "groups": [groups[key] for key in sorted(groups)],
    }


def aggregate_nykaa_financials(queryset):
    items = queryset.filter(
        order__marketplace_account__marketplace="NYKAA"
    ).order_by().values_list(
        "order__currency",
        "status",
        "raw_data",
    )

    return summarize_nykaa_rows(
        (currency, status, extract_nykaa_amounts(raw_data))
        for currency, status, raw_data in items.iterator(chunk_size=500)
    )
