"""Amazon report financial aggregation.

Preserves unknown amounts and separates currencies.
All calculations use the caller's existing filtered scope.
"""

from decimal import Decimal, InvalidOperation


AMOUNT_FIELDS = (
    "item_price",
    "item_tax",
    "shipping_price",
    "shipping_tax",
    "gift_wrap_price",
    "gift_wrap_tax",
    "item_promotion_discount",
    "ship_promotion_discount",
)


def extract_amazon_amounts(raw_data):

    raw_data = raw_data if isinstance(raw_data, dict) else {}

    result = {}

    for field in AMOUNT_FIELDS:

        value = raw_data.get("reported_" + field)

        if value is None or value == "":

            result[field] = None

            continue

        try:

            amount = Decimal(str(value))

            result[field] = (
                amount if amount.is_finite() else None
            )

        except (InvalidOperation, ValueError):

            result[field] = None

    return result


def summarize_amazon_rows(rows):

    groups = {}

    for currency, status, amounts in rows:

        currency = currency or "Unknown"

        if currency not in groups:

            groups[currency] = {
                "currency": currency,
                "items": 0,
                "missing_item_price": 0,
                "priced_items": 0,

                **dict.fromkeys(AMOUNT_FIELDS),

                "delivered_item_price": None,
                "cancelled_item_price": None,
                "non_cancelled_item_price": None,
            }

        group = groups[currency]

        group["items"] += 1

        for field in AMOUNT_FIELDS:

            amount = amounts.get(field)

            if amount is not None:

                group[field] = (
                    (group[field] or Decimal("0.00"))
                    + amount
                )

        price = amounts.get("item_price")

        if price is None:

            group["missing_item_price"] += 1

            continue

        group["priced_items"] += 1

        if status == "delivered":

            group["delivered_item_price"] = (
                (group["delivered_item_price"] or Decimal("0.00"))
                + price
            )

        key = (
            "cancelled_item_price"
            if status == "cancelled"
            else "non_cancelled_item_price"
        )

        group[key] = (
            (group[key] or Decimal("0.00"))
            + price
        )

    for group in groups.values():

        group["metrics"] = [
            ("Reported Item Price", group["item_price"]),
            ("Delivered Item Price", group["delivered_item_price"]),
            ("Item Tax", group["item_tax"]),
            ("Promotion Discounts", group["item_promotion_discount"]),
            ("Cancelled Item Price", group["cancelled_item_price"]),
            ("Non-cancelled Item Price", group["non_cancelled_item_price"]),
        ]

        for field, label in [
            ("shipping_price", "Shipping Price"),
            ("shipping_tax", "Shipping Tax"),
            ("gift_wrap_price", "Gift Wrap Price"),
            ("gift_wrap_tax", "Gift Wrap Tax"),
            ("ship_promotion_discount", "Shipping Promotion Discount"),
        ]:

            if group[field] is not None:

                group["metrics"].append(
                    (label, group[field])
                )

    return {
        "items": sum(
            group["items"]
            for group in groups.values()
        ),
        "groups": [
            groups[key]
            for key in sorted(groups)
        ],
    }


def aggregate_amazon_financials(queryset):

    items = queryset.filter(
        order__marketplace_account__marketplace="AMAZON"
    ).order_by().values_list(
        "order__currency",
        "status",
        "raw_data",
    )

    return summarize_amazon_rows(
        (
            currency,
            status,
            extract_amazon_amounts(raw_data),
        )
        for currency, status, raw_data in items.iterator(
            chunk_size=500
        )
    )
