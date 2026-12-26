
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from main.models import (
    MarketplaceAccount,
    MarketplaceShipment,
    MarketplaceWarehouseReceipt,
)


class WarehouseReceivingError(ValueError):
    pass


@transaction.atomic
def scan_return_awb(
    *,
    account_id,
    awb_number,
    received_by,
    courier_name="",
):

    # Initial receiving access: superuser only.
    if (
        not received_by.is_authenticated
        or not received_by.is_active
        or not received_by.is_superuser
    ):
        raise PermissionDenied(
            "Warehouse receiving permission required."
        )

    awb_number = str(awb_number or "").strip()
    courier_name = str(courier_name or "").strip()

    if not awb_number or len(awb_number) > 200:
        raise WarehouseReceivingError(
            "Enter a valid AWB number."
        )

    if len(courier_name) > 150:
        raise WarehouseReceivingError(
            "Invalid courier name."
        )

    account = MarketplaceAccount.objects.select_for_update().get(
        pk=account_id,
        is_active=True,
    )

    # Check existing receipts before creating another one.
    receipts = list(
        MarketplaceWarehouseReceipt.objects.select_for_update()
        .filter(
            marketplace_account=account,
            awb_number__iexact=awb_number,
        )
    )

    if receipts:

        if len(receipts) != 1:
            raise WarehouseReceivingError(
                "Multiple receipts found. Manual verification required."
            )

        receipt = receipts[0]

        if (
            courier_name
            and receipt.courier_name
            and receipt.courier_name.casefold()
                != courier_name.casefold()
        ):
            raise WarehouseReceivingError(
                "Courier differs from existing receipt."
            )

        if receipt.status == "void":
            raise WarehouseReceivingError(
                "Receipt is voided. Administrator review required."
            )

        return {
            "receipt_id": receipt.pk,
            "awb_number": receipt.awb_number,
            "status": receipt.status,
            "created": False,
            "message": "Existing receipt found.",
        }

    shipments = list(
        MarketplaceShipment.objects.select_for_update()
        .filter(
            marketplace_account=account,
            awb_number__iexact=awb_number,
        )
    )

    if courier_name:
        shipments = [
            shipment for shipment in shipments
            if shipment.courier_name.casefold()
                == courier_name.casefold()
        ]

    if len(shipments) > 1:
        raise WarehouseReceivingError(
            "Multiple shipments found. Verify courier and shipment."
        )

    shipment = shipments[0] if shipments else None

    eligible_types = {
        "customer_return",
        "rto",
        "cancelled_return",
    }

    if shipment and (
        not shipment.is_verified
        or shipment.shipment_type not in eligible_types
        or not shipment.items.exists()
    ):
        shipment = None

    receipt = MarketplaceWarehouseReceipt(
        marketplace_account=account,
        shipment=shipment,
        awb_number=(
            shipment.awb_number if shipment else awb_number
        ),
        courier_name=(
            shipment.courier_name if shipment else courier_name
        ),
        received_by=received_by,
        received_at=timezone.now(),
        status=(
            "pending_qc" if shipment else "unmatched"
        ),
    )

    receipt.full_clean()
    receipt.save(force_insert=True)

    return {
        "receipt_id": receipt.pk,
        "awb_number": receipt.awb_number,
        "status": receipt.status,
        "created": True,
        "message": (
            "Shipment identified. Product verification required."
            if shipment else
            "AWB recorded. Manual order mapping required."
        ),
    }
