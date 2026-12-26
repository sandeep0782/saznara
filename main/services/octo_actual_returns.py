
from main.models import MarketplaceWarehouseReceiptItem


RETURN_TYPES = (
    "customer_return",
    "rto",
    "cancelled_return",
)


def empty_totals():

    return {
        "parcels": 0,
        "orders": 0,
        "order_lines": 0,
        "expected": 0,
        "received": 0,
        "confirmed": 0,
        "good": 0,
        "bad": 0,
        "wrong": 0,
        "missing": 0,
        "excess": 0,
    }


def get_actual_returns(
    accounts,
    *,
    date_from=None,
    date_to=None,
    item_ids=None,
):

    queryset = (
        MarketplaceWarehouseReceiptItem.objects.filter(
            receipt__marketplace_account__in=accounts,
            receipt__status="completed",
            receipt__shipment__is_verified=True,
            receipt__shipment__shipment_type__in=RETURN_TYPES,
        )
        .select_related(
            "receipt",
            "receipt__marketplace_account",
            "receipt__shipment",
            "shipment_item",
            "shipment_item__order_item",
            "shipment_item__order_item__order",
        )
        .order_by("id")
    )

    # Date filters follow the order-date reporting period.
    if date_from:
        queryset = queryset.filter(
            shipment_item__order_item__order__order_date__date__gte=date_from
        )

    if date_to:
        queryset = queryset.filter(
            shipment_item__order_item__order__order_date__date__lte=date_to
        )

    if item_ids is not None:
        queryset = queryset.filter(
            shipment_item__order_item_id__in=item_ids
        )

    total = empty_totals()

    by_type = {
        kind: empty_totals()
        for kind in RETURN_TYPES
    }

    by_marketplace = {}
    by_account = {}
    by_item = {}

    identities = {}
    review_required = []

    def add(bucket, values, receipt, item):

        key = id(bucket)

        identity = identities.setdefault(
            key,
            {
                "parcels": set(),
                "orders": set(),
                "order_lines": set(),
            },
        )

        identity["parcels"].add(receipt.pk)
        identity["orders"].add(item.order_id)
        identity["order_lines"].add(item.pk)

        for field in identity:
            bucket[field] = len(identity[field])

        for field, value in values.items():
            bucket[field] += value

    for line in queryset:

        receipt = line.receipt
        shipment = receipt.shipment
        shipment_item = line.shipment_item
        item = shipment_item.order_item
        account = receipt.marketplace_account

        if (
            shipment_item.shipment_id != shipment.pk
            or shipment.marketplace_account_id != account.pk
            or item.order.marketplace_account_id != account.pk
            or line.expected_quantity != shipment_item.quantity
            or line.pending_qc_quantity != 0
            or line.received_quantity != (
                line.good_quantity
                + line.damaged_quantity
                + line.wrong_product_quantity
            )
        ):
            review_required.append(line.pk)
            continue

        kind = shipment.shipment_type

        confirmed = min(
            line.expected_quantity,
            line.good_quantity + line.damaged_quantity,
        )

        values = {
            "expected": line.expected_quantity,
            "received": line.received_quantity,
            "confirmed": confirmed,
            "good": line.good_quantity,
            "bad": line.damaged_quantity,
            "wrong": line.wrong_product_quantity,
            "missing": line.missing_quantity,
            "excess": line.excess_quantity,
        }

        marketplace = by_marketplace.setdefault(
            account.marketplace,
            {
                "total": empty_totals(),
                **{
                    key: empty_totals()
                    for key in RETURN_TYPES
                },
            },
        )

        account_result = by_account.setdefault(
            account.pk,
            {
                "total": empty_totals(),
                **{
                    key: empty_totals()
                    for key in RETURN_TYPES
                },
            },
        )

        item_result = by_item.setdefault(
            item.pk,
            {
                "total": empty_totals(),
                **{
                    key: empty_totals()
                    for key in RETURN_TYPES
                },
                "awbs": [],
                "receipt_ids": [],
            },
        )

        for bucket in (
            total,
            by_type[kind],
            marketplace["total"],
            marketplace[kind],
            account_result["total"],
            account_result[kind],
            item_result["total"],
            item_result[kind],
        ):
            add(bucket, values, receipt, item)

        if shipment.awb_number not in item_result["awbs"]:
            item_result["awbs"].append(shipment.awb_number)

        if receipt.pk not in item_result["receipt_ids"]:
            item_result["receipt_ids"].append(receipt.pk)

    return {
        "total": total,
        "by_type": by_type,
        "by_marketplace": by_marketplace,
        "by_account": by_account,
        "by_item": by_item,
        "review_required": review_required,
    }
