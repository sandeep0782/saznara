
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from main.models import (
    MarketplaceAccount,
    MarketplaceWarehouseReceipt,
    MarketplaceWarehouseReceiptItem,
)

from main.services.octo_warehouse_receiving import (
    WarehouseReceivingError,
)


@transaction.atomic
def complete_return_qc(
    *,
    receipt_id,
    item_results,
    qc_by,
    remarks="",
):

    if (
        not qc_by.is_authenticated
        or not qc_by.is_active
        or not qc_by.is_superuser
    ):
        raise PermissionDenied(
            "Warehouse QC permission required."
        )

    if not isinstance(item_results, dict) or not item_results:
        raise WarehouseReceivingError(
            "Enter QC results for all receipt items."
        )

    remarks = str(remarks or "").strip()

    if len(remarks) > 2000:
        raise WarehouseReceivingError(
            "QC remarks are too long."
        )

    reference = MarketplaceWarehouseReceipt.objects.get(
        pk=receipt_id
    )

    account = MarketplaceAccount.objects.select_for_update().get(
        pk=reference.marketplace_account_id,
        is_active=True,
    )

    receipt = (
        MarketplaceWarehouseReceipt.objects.select_for_update()
        .get(
            pk=receipt_id,
            marketplace_account=account,
        )
    )

    if receipt.status != "pending_qc":
        raise WarehouseReceivingError(
            "Receipt is not available for QC."
        )

    if not receipt.shipment_id:
        raise WarehouseReceivingError(
            "Complete AWB mapping before QC."
        )

    shipment = receipt.shipment

    if (
        not shipment.is_verified
        or shipment.marketplace_account_id != account.pk
        or shipment.shipment_type not in {
            "rto",
            "customer_return",
            "cancelled_return",
        }
    ):
        raise WarehouseReceivingError(
            "Verified return shipment required."
        )

    shipment_items = list(
        shipment.items.select_for_update()
        .select_related("order_item__order")
        .order_by("id")
    )

    if not shipment_items:
        raise WarehouseReceivingError(
            "No mapped shipment products found."
        )

    existing_lines = {
        line.shipment_item_id: line
        for line in receipt.items.select_for_update()
    }

    expected_ids = {
        item.pk for item in shipment_items
    }

    if any(type(key) is not int for key in item_results):
        raise WarehouseReceivingError(
            "Invalid shipment item reference."
        )

    if set(item_results) != expected_ids:
        raise WarehouseReceivingError(
            "QC results are required for every mapped product."
        )

    if not set(existing_lines).issubset(expected_ids):
        raise WarehouseReceivingError(
            "Receipt product mapping is inconsistent."
        )

    totals = {
        "expected_quantity": 0,
        "received_quantity": 0,
        "good_quantity": 0,
        "damaged_quantity": 0,
        "wrong_product_quantity": 0,
        "missing_quantity": 0,
        "excess_quantity": 0,
    }

    prepared = []

    for shipment_item in shipment_items:

        if (
            shipment_item.order_item.order.marketplace_account_id
            != account.pk
        ):
            raise WarehouseReceivingError(
                "Shipment product account mismatch."
            )

        result = item_results[shipment_item.pk]

        if not isinstance(result, dict):
            raise WarehouseReceivingError(
                "Invalid product QC results."
            )

        quantities = {}

        for field in (
            "received_quantity",
            "good_quantity",
            "damaged_quantity",
            "wrong_product_quantity",
        ):

            value = result.get(field)

            if (
                type(value) is not int
                or value < 0
                or value > 2147483647
            ):
                raise WarehouseReceivingError(
                    f"Invalid quantity: {field}."
                )

            quantities[field] = value

        received = quantities["received_quantity"]
        good = quantities["good_quantity"]
        damaged = quantities["damaged_quantity"]
        wrong = quantities["wrong_product_quantity"]

        if received != good + damaged + wrong:
            raise WarehouseReceivingError(
                "Received quantity must equal "
                "good + bad + wrong product quantities."
            )

        expected = shipment_item.quantity

        missing = max(expected - received, 0)
        excess = max(received - expected, 0)

        line_remarks = str(
            result.get("remarks") or ""
        ).strip()

        if len(line_remarks) > 2000:
            raise WarehouseReceivingError(
                "Product QC remarks are too long."
            )

        if (
            missing or excess or damaged or wrong
        ) and not line_remarks:
            raise WarehouseReceivingError(
                "Enter product remarks for quantity "
                "or condition discrepancies."
            )

        line = existing_lines.get(shipment_item.pk)

        if line is None:

            line = MarketplaceWarehouseReceiptItem(
                receipt=receipt,
                shipment_item=shipment_item,
                expected_quantity=expected,
            )

        elif line.expected_quantity != expected:

            raise WarehouseReceivingError(
                "Expected quantity has changed. Review required."
            )

        line.received_quantity = received
        line.good_quantity = good
        line.damaged_quantity = damaged
        line.wrong_product_quantity = wrong
        line.remarks = line_remarks

        line.full_clean()

        prepared.append(line)

        totals["expected_quantity"] += expected
        totals["received_quantity"] += received
        totals["good_quantity"] += good
        totals["damaged_quantity"] += damaged
        totals["wrong_product_quantity"] += wrong
        totals["missing_quantity"] += missing
        totals["excess_quantity"] += excess

    for line in prepared:
        line.save()

    receipt.status = "completed"
    receipt.qc_by = qc_by
    receipt.qc_at = timezone.now()

    if remarks:
        receipt.remarks = (
            receipt.remarks + "\n" + remarks
        ).strip()

    receipt.full_clean()

    receipt.save(update_fields=[
        "status",
        "qc_by",
        "qc_at",
        "remarks",
        "updated_at",
    ])

    return {
        "receipt_id": receipt.pk,
        "awb_number": receipt.awb_number,
        "status": receipt.status,
        "has_discrepancy": any(
            totals[field] > 0
            for field in (
                "damaged_quantity",
                "wrong_product_quantity",
                "missing_quantity",
                "excess_quantity",
            )
        ),
        **totals,
    }
