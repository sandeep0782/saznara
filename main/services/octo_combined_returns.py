
"""
Combined marketplace return reconciliation.

Marketplace-reported statuses and verified warehouse
receipts remain separate. No inventory updates.
"""

from collections import Counter
from datetime import date
from decimal import Decimal

from django.core.paginator import Paginator
from django.db.models import Q
from django.utils import timezone

from main.models import (
    MarketplaceAccount,
    MarketplaceOrder,
    MarketplaceOrderItem,
    MarketplaceWarehouseReceipt,
)

from main.services.octo_return_reconciliation import (
    get_return_reconciliation,
)


RTO_STATUSES = {
    "rto_initiated",
    "rto_complete",
    "rto_locked",
    "rto_ofd",
    "rto_delivery_failed",
}

RETURN_STATUSES = RTO_STATUSES | {
    "customer_return",
    "cancelled",
}

STATUS_CHOICES = {
    value: label
    for value, label in MarketplaceOrder.Status.choices
    if value in RETURN_STATUSES
}

STATUS_CHOICES["verification_review"] = "Verification Review"

WAREHOUSE_FIELDS = (
    "expected",
    "received",
    "good",
    "bad",
    "wrong",
    "missing",
    "excess",
    "pending_qc",
    "awaiting_receipt",
    "inspected",
)


def blank_warehouse(status):

    return {
        **dict.fromkeys(WAREHOUSE_FIELDS),
        "inspected": 0,
        "awbs": [],
        "awb_display": "",
        "receipt_ids": [],
        "shipment_types": [],
        "review_required": False,
        "status": (
            "Return Not Confirmed"
            if status == "cancelled"
            else "AWB Mapping Pending"
        ),
    }


def sum_known(values):

    values = [
        value for value in values
        if value is not None
    ]

    return sum(values) if values else None


def money_total(rows, field):

    values = [
        row[field]
        for row in rows
        if row[field] is not None
    ]

    return (
        sum(values, Decimal("0.00"))
        if values else None
    )


def summarize(rows):

    counts = Counter(row["status"] for row in rows)

    return {
        "total_orders": len({
            row["order_id"] for row in rows
        }),
        "total_items": len(rows),
        "total_units": sum(
            row["quantity"] for row in rows
        ),
        "total_rto": sum(
            counts[value] for value in RTO_STATUSES
        ),
        "customer_return": counts["customer_return"],
        "cancelled": counts["cancelled"],
        "verification_review": counts["verification_review"],
        "assumed_quantity_items": sum(
            row["quantity_basis"] == "assumed_one_per_line"
            for row in rows
        ),
        "mapped_items": sum(
            row["internal_sku_id"] is not None
            for row in rows
        ),
        "unmapped_items": sum(
            row["internal_sku_id"] is None
            for row in rows
        ),
    }



def build_actual_comparison(rows, actual):

    result = {
        "reported_return": 0,
        "actual_return": 0,
        "reported_rto": 0,
        "actual_rto": 0,
        "reported_cancel": 0,
        "actual_cancel": 0,
        "confirmed_units": 0,
        "received_units": 0,
        "matched_lines": 0,
        "unconfirmed_lines": 0,
        "type_mismatch_lines": 0,
        "partial_lines": 0,
    }

    for row in rows:

        reported = row["reported_status"]

        if reported == "customer_return":
            result["reported_return"] += 1
            reported_kind = "customer_return"

        elif reported in RTO_STATUSES:
            result["reported_rto"] += 1
            reported_kind = "rto"

        elif reported == "cancelled":
            result["reported_cancel"] += 1
            reported_kind = "cancelled_return"

        else:
            reported_kind = None

        warehouse = actual["by_item"].get(row["item_id"])

        confirmed_types = set()

        if warehouse:

            for kind, field in (
                ("customer_return", "actual_return"),
                ("rto", "actual_rto"),
                ("cancelled_return", "actual_cancel"),
            ):

                if warehouse[kind]["confirmed"] > 0:

                    result[field] += 1
                    confirmed_types.add(kind)

            result["confirmed_units"] += (
                warehouse["total"]["confirmed"]
            )

            result["received_units"] += (
                warehouse["total"]["received"]
            )

            if (
                0 < warehouse["total"]["confirmed"]
                < row["quantity"]
            ):
                result["partial_lines"] += 1

        if reported_kind:

            if not confirmed_types:
                result["unconfirmed_lines"] += 1

            elif confirmed_types == {reported_kind}:
                result["matched_lines"] += 1

            else:
                result["type_mismatch_lines"] += 1

        elif confirmed_types:

            result["type_mismatch_lines"] += 1

    result["return_difference"] = (
        result["reported_return"] - result["actual_return"]
    )

    result["rto_difference"] = (
        result["reported_rto"] - result["actual_rto"]
    )

    result["cancel_difference"] = (
        result["reported_cancel"] - result["actual_cancel"]
    )

    return result


def get_combined_returns(accounts, params):
    from main.services.octo_nykaa_financials import (
        extract_nykaa_amounts,
        summarize_nykaa_rows,
    )
    from main.services.octo_amazon_financials import (
        extract_amazon_amounts, summarize_amazon_rows,
    )

    marketplace = params.get("marketplace", "").strip()
    account_id = params.get("account", "").strip()
    status = params.get("status", "").strip()
    search = params.get("q", "").strip()[:200]
    date_from = params.get("date_from", "").strip()
    date_to = params.get("date_to", "").strip()

    marketplace_choices = list(
        MarketplaceAccount._meta.get_field(
            "marketplace"
        ).choices
    )

    selected_accounts = accounts
    filter_error = ""

    if marketplace:

        if marketplace not in dict(marketplace_choices):
            filter_error = "Invalid marketplace."
        else:
            selected_accounts = selected_accounts.filter(
                marketplace=marketplace
            )

    if account_id:

        if (
            account_id.isascii()
            and account_id.isdigit()
            and len(account_id) <= 19
            and 0 < int(account_id) <= 9223372036854775807
        ):

            selected_accounts = selected_accounts.filter(
                pk=int(account_id)
            )

            if not selected_accounts.exists():
                filter_error = "Marketplace account unavailable."

        else:
            filter_error = "Invalid marketplace account."

    if status and status not in STATUS_CHOICES:
        filter_error = "Invalid return status."

    try:

        start = date.fromisoformat(date_from) if date_from else None
        end = date.fromisoformat(date_to) if date_to else None

        if start and end and start > end:
            raise ValueError

    except ValueError:

        start = end = None
        filter_error = "Invalid date range."

    if filter_error:
        selected_accounts = accounts.none()

    warehouse_results = get_return_reconciliation(
        selected_accounts,
        by_item=True,
    )

    items = MarketplaceOrderItem.objects.filter(
        order__marketplace_account__in=selected_accounts
    ).filter(
        Q(status__in=RETURN_STATUSES)
        | Q(pk__in=warehouse_results.keys())
    )

    if start:
        items = items.filter(
            order__order_date__date__gte=start
        )

    if end:
        items = items.filter(
            order__order_date__date__lte=end
        )

    items = items.select_related(
        "order",
        "order__marketplace_account",
        "order__marketplace_account__seller",
        "internal_sku",
    ).order_by(
        "-order__order_date",
        "-order_id",
        "-pk",
    )

    rows = []

    for item in items:

        order = item.order
        account = order.marketplace_account

        reported_status = item.status
        effective_status = reported_status

        warehouse = warehouse_results.get(item.pk)

        if warehouse is not None:

            warehouse = dict(warehouse)
            types = set(warehouse["shipment_types"])

            if reported_status == "delivered" and (
                types == {"customer_return"}
            ):
                effective_status = "customer_return"

            elif reported_status not in RETURN_STATUSES:
                effective_status = "verification_review"

            if effective_status in RTO_STATUSES:
                allowed_types = {"rto"}

            elif effective_status == "customer_return":
                allowed_types = {"customer_return"}

            elif effective_status == "cancelled":
                allowed_types = {"cancelled_return"}

            else:
                allowed_types = set()

            if (
                not types.issubset(allowed_types)
                or warehouse["expected"] > item.quantity
            ):

                warehouse["review_required"] = True
                warehouse["status"] = "Review Required"

            elif (
                warehouse["expected"] < item.quantity
                and effective_status in RTO_STATUSES
                and item.quantity_basis == "reported"
                and not warehouse["review_required"]
            ):

                warehouse["status"] = "Partial AWB Mapping"

        else:

            warehouse = blank_warehouse(effective_status)

        if status and effective_status != status:
            continue

        if search:

            searchable = " ".join([
                order.marketplace_order_id,
                item.marketplace_order_item_id,
                item.marketplace_release_id,
                item.seller_sku,
                item.product_name,
                item.internal_sku.sku if item.internal_sku_id else "",
                warehouse["awb_display"],
            ]).casefold()

            if search.casefold() not in searchable:
                continue

        ordered_at = order.order_date

        if timezone.is_aware(ordered_at):
            ordered_at = timezone.localtime(ordered_at)

        rows.append({
            "item_id": item.pk,
            "order_id": order.pk,
            "marketplace_order_id": order.marketplace_order_id,
            "marketplace_order_item_id": item.marketplace_order_item_id,
            "marketplace_release_id": item.marketplace_release_id,
            "marketplace_account_id": account.pk,
            "marketplace": account.marketplace,
            "account_name": account.account_name,
            "seller": account.seller.company,
            "order_date": ordered_at.date(),
            "seller_sku": item.seller_sku,
            "product_name": item.product_name,
            "size": item.size,
            "quantity": item.quantity,
            "quantity_basis": item.quantity_basis,
            "internal_sku_id": item.internal_sku_id,
            "internal_sku": (
                item.internal_sku.sku
                if item.internal_sku_id else ""
            ),
            "status": effective_status,
            "status_label": STATUS_CHOICES[effective_status],
            "reported_status": reported_status,
            "raw_status": item.reported_status,
            "supplier_listed_price": item.supplier_listed_price,
            "supplier_discounted_price": item.supplier_discounted_price,
            "reported_mrp": item.reported_mrp,
            "reported_final_amount": item.reported_final_amount,
            "reported_seller_price": item.reported_seller_price,
            "currency": order.currency,
            "nykaa_amounts": (
                extract_nykaa_amounts(item.raw_data)
                if account.marketplace == "NYKAA" else {}
            ),
            "amazon_amounts": (
                extract_amazon_amounts(item.raw_data)
                if account.marketplace == "AMAZON" else {}
            ),
            "warehouse": warehouse,
        })

    from main.services.octo_actual_returns import get_actual_returns

    actual = get_actual_returns(
        selected_accounts,
        item_ids=[row["item_id"] for row in rows],
    )

    comparison_totals = build_actual_comparison(
        rows, actual
    )

    for row in rows:

        row["actual_comparison"] = build_actual_comparison(
            [row], actual
        )

    totals = summarize(rows)

    counts = Counter(row["status"] for row in rows)

    reported_counts = Counter(
        row["reported_status"] for row in rows
    )

    warehouse_totals = {
        field: sum_known(
            row["warehouse"][field] for row in rows
        )
        for field in WAREHOUSE_FIELDS
    }

    warehouse_totals.update({

        "mapped_items": sum(
            bool(row["warehouse"]["awbs"])
            for row in rows
        ),

        "review_items": sum(
            row["warehouse"]["review_required"]
            for row in rows
        ),

        "mapping_pending_items": sum(
            row["warehouse"]["status"] in {
                "AWB Mapping Pending",
                "Partial AWB Mapping",
            }
            for row in rows
        ),

        "unconfirmed_cancellations": sum(
            row["status"] == "cancelled"
            and "cancelled_return" not in
                row["warehouse"]["shipment_types"]
            for row in rows
        ),

        "verified_customer_returns": sum(
            "customer_return" in
                row["warehouse"]["shipment_types"]
            for row in rows
        ),

        "verified_cancellation_returns": sum(
            "cancelled_return" in
                row["warehouse"]["shipment_types"]
            for row in rows
        ),

        "unmatched_receipts": (
            MarketplaceWarehouseReceipt.objects.filter(
                marketplace_account__in=selected_accounts,
                status="unmatched",
            ).count()
        ),

    })

    marketplace_summary = []

    for name in sorted({
        row["marketplace"] for row in rows
    }):

        subset = [
            row for row in rows
            if row["marketplace"] == name
        ]

        marketplace_summary.append({
            "marketplace": name,
            **summarize(subset),
            **build_actual_comparison(subset, actual),
        })

    meesho = [
        row for row in rows
        if row["marketplace"] == "MEESHO"
    ]

    myntra = [
        row for row in rows
        if row["marketplace"] == "MYNTRA"
    ]

    filter_params = params.copy()
    filter_params.pop("page", None)

    return {

        **totals,

        "accounts": accounts,
        "marketplace_choices": marketplace_choices,
        "status_choices": list(STATUS_CHOICES.items()),

        "selected_marketplace": marketplace,
        "selected_account": account_id,
        "selected_status": status,
        "search": search,
        "date_from": date_from,
        "date_to": date_to,
        "filter_error": filter_error,

        "status_counts": dict(counts),
        "reported_status_counts": dict(reported_counts),

        "reported_rto": sum(
            reported_counts[value]
            for value in RTO_STATUSES
        ),

        "reported_customer_returns": (
            reported_counts["customer_return"]
        ),

        "reported_cancellations": (
            reported_counts["cancelled"]
        ),

        "warehouse_totals": warehouse_totals,
        "marketplace_summary": marketplace_summary,
        "comparison_totals": comparison_totals,

        "nykaa_totals": summarize_nykaa_rows(
            (row["currency"], row["reported_status"], row["nykaa_amounts"])
            for row in rows if row["marketplace"] == "NYKAA"
        ),
        "amazon_totals": summarize_amazon_rows(
            (row["currency"], row["reported_status"], row["amazon_amounts"])
            for row in rows if row["marketplace"] == "AMAZON"
        ),
        "meesho_totals": {
            "listed": money_total(meesho, "supplier_listed_price"),
            "discounted": money_total(meesho, "supplier_discounted_price"),
        },

        "myntra_totals": {
            "mrp": money_total(myntra, "reported_mrp"),
            "final_amount": money_total(myntra, "reported_final_amount"),
            "seller_price": money_total(myntra, "reported_seller_price"),
        },

        "page_obj": Paginator(rows, 50).get_page(
            params.get("page")
        ),

        "filter_query": filter_params.urlencode(),

    }
