
from django.db.models import Q

from main.models import (
    MarketplaceAccount,
    MarketplaceOrderItem,
    MarketplaceShipment,
    MarketplaceWarehouseReceipt,
)


REFERENCE_FIELDS = {

    "MEESHO": {
        "order": [
            "marketplace_order_id",
            "marketplace_order_item_id",
        ],
        "packet": [
            "packet_id",
        ],
    },

    "MYNTRA": {
        "tracking": [
            "original_fields__order tracking number",
        ],
        "order": [
            "original_fields__order id fk",
            "original_fields__order line id",
            "original_fields__order release id",
            "original_fields__seller order id",
            "original_fields__store order id",
            "order_release_id",
        ],
        "packet": [
            "packet_id",
            "original_fields__packet id",
            "original_fields__seller packet id",
        ],
    },

    "FLIPKART": {
        "forward_awb": [
            "forward_tracking_id",
            "original_fields__delivery_tracking_id",
        ],
        "order": [
            "original_fields__order_id",
            "original_fields__order_item_id",
        ],
        "return_reference": [
            "marketplace_return_id",
            "original_fields__return_id",
        ],
    },

    "AMAZON": {
        "order": [
            "original_fields__amazon-order-id",
            "original_fields__order-item-id",
            "original_fields__merchant-order-id",
        ],
    },

    "NYKAA": {
        "tracking": [
            "original_fields__awbno",
        ],
        "order": [
            "original_fields__magentoorderno",
            "original_fields__orderno",
            "original_fields__original orderno",
        ],
        "return_reference": [
            "original_fields__return code",
        ],
    },
}


def search_return_reference(
    reference,
    *,
    user,
    account_id=None,
):

    from django.core.exceptions import PermissionDenied

    if (
        not user.is_authenticated
        or not user.is_active
        or not user.is_superuser
    ):
        raise PermissionDenied(
            "Warehouse search permission required."
        )

    reference = str(reference or "").strip()

    if not reference or len(reference) > 200:
        raise ValueError("Enter a valid reference number.")

    accounts = MarketplaceAccount.objects.filter(
        is_active=True
    )

    if account_id is not None:
        accounts = accounts.filter(pk=account_id)

    results = {}

    for account in accounts:

        account_items = MarketplaceOrderItem.objects.filter(
            order__marketplace_account=account
        ).select_related(
            "order",
            "internal_sku",
        )

        queries = {
            "order": (
                Q(order__marketplace_order_id__iexact=reference)
                | Q(marketplace_order_item_id__iexact=reference)
                | Q(marketplace_release_id__iexact=reference)
            ),
            "packet": Q(
                order__packet_id__iexact=reference
            ),
        }

        for kind, fields in REFERENCE_FIELDS.get(
            account.marketplace, {}
        ).items():

            for field in fields:

                query = Q(**{
                    f"raw_data__{field}__iexact": reference
                })

                queries[kind] = (
                    queries.get(kind, Q()) | query
                )

        for kind, query in queries.items():

            for item in account_items.filter(query):

                key = (account.pk, item.pk)

                if key not in results:
                    results[key] = {
                        "account_id": account.pk,
                        "marketplace": account.marketplace,
                        "account_name": account.account_name,
                        "item_id": item.pk,
                        "order_number": (
                            item.order.marketplace_order_id
                        ),
                        "order_item_number": (
                            item.marketplace_order_item_id
                        ),
                        "seller_sku": item.seller_sku,
                        "product_name": item.product_name,
                        "internal_sku": (
                            item.internal_sku.sku
                            if item.internal_sku_id
                            else ""
                        ),
                        "quantity": item.quantity,
                        "status": item.status,
                        "match_types": [],
                    }

                results[key]["match_types"].append(kind)

    shipments = list(
        MarketplaceShipment.objects.filter(
            marketplace_account__in=accounts,
            awb_number__iexact=reference,
        ).values(
            "id",
            "marketplace_account_id",
            "awb_number",
            "courier_name",
            "shipment_type",
            "is_verified",
        )
    )

    receipts = list(
        MarketplaceWarehouseReceipt.objects.filter(
            marketplace_account__in=accounts,
            awb_number__iexact=reference,
        ).values(
            "id",
            "marketplace_account_id",
            "awb_number",
            "status",
        )
    )

    matched_accounts = sorted(
        {row["account_id"] for row in results.values()}
        | {
            row["marketplace_account_id"]
            for row in shipments
        }
        | {
            row["marketplace_account_id"]
            for row in receipts
        }
    )

    return {
        "reference": reference,
        "account_ids": matched_accounts,
        "account_count": len(matched_accounts),
        "items": list(results.values()),
        "shipments": shipments,
        "receipts": receipts,
    }
