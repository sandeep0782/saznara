
from main.models import MarketplaceShipmentItem


def get_return_reconciliation(accounts, *, by_item=False):

    results = {}

    shipment_items = (
        MarketplaceShipmentItem.objects.filter(
            shipment__marketplace_account__in=accounts,
            shipment__is_verified=True,
            shipment__shipment_type__in=[
                "rto",
                "customer_return",
                "cancelled_return",
            ],
        )
        .select_related(
            "shipment",
            "shipment__warehouse_receipt",
            "order_item",
            "order_item__order",
        )
        .prefetch_related("receipt_items")
        .order_by("id")
    )

    for item in shipment_items:

        shipment = item.shipment
        order_item = item.order_item
        order = order_item.order

        if (
            order.marketplace_account_id
            != shipment.marketplace_account_id
        ):
            continue

        receipt = getattr(
            shipment,
            "warehouse_receipt",
            None,
        )

        if receipt and receipt.status == "void":
            continue

        key = (
            order_item.pk
            if by_item else (
                order.marketplace_account_id,
                order.marketplace_order_id,
                order_item.seller_sku,
            )
        )

        if key not in results:

            results[key] = {
                "awbs": [],
                "receipt_ids": [],
                "shipment_types": [],
                "expected": 0,
                "received": None,
                "good": None,
                "bad": None,
                "wrong": None,
                "missing": None,
                "excess": None,
                "pending_qc": 0,
                "awaiting_receipt": 0,
                "inspected": 0,
                "review_required": False,
                "internal_sku_mapped": True,
                "status": "",
            }

        row = results[key]

        if shipment.awb_number not in row["awbs"]:
            row["awbs"].append(shipment.awb_number)

        if shipment.shipment_type not in row["shipment_types"]:
            row["shipment_types"].append(
                shipment.shipment_type
            )

        row["expected"] += item.quantity

        if not order_item.internal_sku_id:
            row["internal_sku_mapped"] = False

        if receipt is None:

            row["awaiting_receipt"] += item.quantity
            continue

        if (
            receipt.marketplace_account_id
            != shipment.marketplace_account_id
        ):
            row["review_required"] = True
            continue

        if receipt.pk not in row["receipt_ids"]:
            row["receipt_ids"].append(receipt.pk)

        if receipt.status == "disputed":

            row["review_required"] = True
            continue

        if receipt.status == "pending_qc":

            row["pending_qc"] += item.quantity
            continue

        if receipt.status != "completed":

            row["review_required"] = True
            continue

        lines = [
            line
            for line in item.receipt_items.all()
            if line.receipt_id == receipt.pk
        ]

        if len(lines) != 1:

            row["review_required"] = True
            continue

        line = lines[0]

        if (
            line.expected_quantity != item.quantity
            or line.pending_qc_quantity != 0
        ):
            row["review_required"] = True
            continue

        quantities = {
            "received": line.received_quantity,
            "good": line.good_quantity,
            "bad": line.damaged_quantity,
            "wrong": line.wrong_product_quantity,
            "missing": line.missing_quantity,
            "excess": line.excess_quantity,
        }

        for field, value in quantities.items():

            if row[field] is None:
                row[field] = 0

            row[field] += value

        row["inspected"] += item.quantity

        if (
            line.damaged_quantity
            or line.wrong_product_quantity
            or line.missing_quantity
            or line.excess_quantity
        ):
            row["review_required"] = True

    for row in results.values():

        if row["review_required"]:

            row["status"] = "Review Required"

        elif row["pending_qc"]:

            row["status"] = (
                "Partial QC"
                if row["inspected"]
                else "Pending QC"
            )

        elif row["awaiting_receipt"]:

            row["status"] = (
                "Partial Receipt"
                if row["inspected"]
                else "Awaiting Receipt"
            )

        elif row["inspected"] == row["expected"]:

            row["status"] = "QC Completed"

        else:

            row["status"] = "Review Required"

        row["awb_display"] = ", ".join(row["awbs"])

    return results
