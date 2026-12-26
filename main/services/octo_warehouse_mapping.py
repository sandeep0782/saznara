
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from main.models import (
    MarketplaceAccount,
    MarketplaceOrderItem,
    MarketplaceShipment,
    MarketplaceShipmentItem,
    MarketplaceWarehouseReceipt,
    MarketplaceWarehouseReceiptItem,
)

from main.services.octo_warehouse_receiving import (
    WarehouseReceivingError,
)


ALLOWED_RETURN_STATUSES = {
    "rto": {
        "rto_initiated",
        "rto_complete",
        "rto_locked",
        "rto_ofd",
        "rto_delivery_failed",
    },
    "customer_return": {
        "delivered",
        "customer_return",
    },
    "cancelled_return": {
        "cancelled",
    },
}


@transaction.atomic
def map_return_receipt(
    *,
    receipt_id,
    item_quantities,
    shipment_type,
    courier_name,
    verified_by,
    verification_notes,
):

    if (
        not verified_by.is_authenticated
        or not verified_by.is_active
        or not verified_by.is_superuser
    ):
        raise PermissionDenied(
            "Warehouse mapping permission required."
        )

    if shipment_type not in ALLOWED_RETURN_STATUSES:
        raise WarehouseReceivingError(
            "Select a valid return type."
        )

    courier_name = str(courier_name or "").strip()
    verification_notes = str(
        verification_notes or ""
    ).strip()

    if not courier_name or len(courier_name) > 150:
        raise WarehouseReceivingError(
            "A valid courier name is required."
        )

    if len(verification_notes) > 2000:
        raise WarehouseReceivingError(
            "Verification notes cannot exceed 2000 characters."
        )

    if not isinstance(item_quantities, dict) or not item_quantities:
        raise WarehouseReceivingError(
            "Select at least one order item."
        )

    if len(item_quantities) > 100:
        raise WarehouseReceivingError(
            "Too many order items selected."
        )

    receipt_reference = MarketplaceWarehouseReceipt.objects.get(
        pk=receipt_id
    )

    account = MarketplaceAccount.objects.select_for_update().get(
        pk=receipt_reference.marketplace_account_id,
        is_active=True,
    )

    receipt = (
        MarketplaceWarehouseReceipt.objects.select_for_update()
        .get(pk=receipt_id, marketplace_account=account)
    )

    if receipt.status != "unmatched" or receipt.shipment_id:
        raise WarehouseReceivingError(
            "Receipt is already mapped or unavailable."
        )

    if receipt.items.exists():
        raise WarehouseReceivingError(
            "Receipt already contains product records."
        )

    if (
        receipt.courier_name
        and receipt.courier_name.casefold()
            != courier_name.casefold()
    ):
        raise WarehouseReceivingError(
            "Courier differs from the scanned receipt."
        )

    other_receipts = (
        MarketplaceWarehouseReceipt.objects.filter(
            marketplace_account=account,
            awb_number__iexact=receipt.awb_number,
        ).exclude(pk=receipt.pk)
    )

    if other_receipts.exists():
        raise WarehouseReceivingError(
            "Another receipt uses this AWB. Review required."
        )

    if MarketplaceShipment.objects.filter(
        marketplace_account=account,
        awb_number__iexact=receipt.awb_number,
    ).exists():
        raise WarehouseReceivingError(
            "Existing AWB shipment found. Manual review required."
        )

    selected = []

    for item_id, quantity in item_quantities.items():

        if type(item_id) is not int or item_id <= 0:
            raise WarehouseReceivingError(
                "Invalid order item."
            )

        if type(quantity) is not int or quantity <= 0:
            raise WarehouseReceivingError(
                "Quantity must be a positive integer."
            )

        item = (
            MarketplaceOrderItem.objects.select_for_update()
            .select_related("order")
            .filter(
                pk=item_id,
                order__marketplace_account=account,
            ).first()
        )

        if not item:
            raise WarehouseReceivingError(
                "Order item does not belong to this account."
            )

        if item.status not in ALLOWED_RETURN_STATUSES[
            shipment_type
        ]:
            raise WarehouseReceivingError(
                f"Order {item.order.marketplace_order_id} "
                "is not eligible for the selected return type."
            )

        allocated = MarketplaceShipmentItem.objects.filter(
            order_item=item,
            shipment__shipment_type__in=[
                "rto",
                "customer_return",
                "cancelled_return",
            ],
        ).aggregate(total=Sum("quantity"))["total"] or 0

        available = item.quantity - allocated

        if quantity > available:
            raise WarehouseReceivingError(
                f"Quantity exceeds available return allocation "
                f"for {item.seller_sku}."
            )

        selected.append((item, quantity))

    shipment = MarketplaceShipment(
        marketplace_account=account,
        awb_number=receipt.awb_number,
        courier_name=courier_name,
        shipment_type=shipment_type,
        mapping_source="manual",
        is_verified=True,
        verified_by=verified_by,
        verified_at=timezone.now(),
        notes=verification_notes,
    )

    shipment.full_clean()
    shipment.save(force_insert=True)

    receipt.shipment = shipment
    receipt.courier_name = courier_name
    receipt.status = "pending_qc"

    receipt.full_clean()
    receipt.save(update_fields=[
        "shipment",
        "courier_name",
        "status",
        "updated_at",
    ])

    total_expected = 0

    for item, quantity in selected:

        shipment_item = MarketplaceShipmentItem(
            shipment=shipment,
            order_item=item,
            quantity=quantity,
        )

        shipment_item.full_clean()
        shipment_item.save(force_insert=True)

        receipt_item = MarketplaceWarehouseReceiptItem(
            receipt=receipt,
            shipment_item=shipment_item,
            expected_quantity=quantity,
            received_quantity=0,
            good_quantity=0,
            damaged_quantity=0,
            wrong_product_quantity=0,
        )

        receipt_item.full_clean()
        receipt_item.save(force_insert=True)

        total_expected += quantity

    return {
        "receipt_id": receipt.pk,
        "shipment_id": shipment.pk,
        "awb_number": shipment.awb_number,
        "mapped_items": len(selected),
        "expected_quantity": total_expected,
        "status": receipt.status,
    }
